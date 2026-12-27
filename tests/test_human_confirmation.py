"""Check that no template runs a listed tool unless the user says yes.

Each template is rendered with its shipped Gmail configuration and installed
from its own manifest. The rendered agent is then started the way its README
says, and driven through its terminal prompts against local stand-ins for
Arcade and the model, so nothing leaves this machine.
"""

import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

from fake_services import FakeServices  # noqa: E402
from render_utils import create_agent  # noqa: E402
from tutorial_utils import strip_markers_in_directory  # noqa: E402

CONFIGS = {
    "py_langchain": "py-langchain-Gmail",
    "py_crewai": "py-crew_ai-Gmail",
    "py_openai_agents_sdk": "py-openai_agents_sdk-Gmail",
    "py_google_adk": "py-google_adk-Gmail",
    "ts_langchain": "ts-langchain-Gmail",
}

# A reasoning model whose name frameworks may not recognize
MODEL = "gpt-6-luna"

SEND, TRASH, LIST = "Gmail.SendEmail", "Gmail.TrashEmail", "Gmail.ListEmails"

QUESTION = re.compile(r"(\[y/n\]|\(y/n\)|either y or n\)): $")
CHAT = re.compile(r"(You: |User: |> )$")


@pytest.fixture(scope="session", params=CONFIGS)
def agent(request, tmp_path_factory):
    """A rendered and installed agent, as (template, directory, command)."""
    template = request.param
    config = json.loads(
        (REPO_ROOT / "agent-configurations" / template / f"{CONFIGS[template]}.json").read_text())
    directory = tmp_path_factory.mktemp(template)
    create_agent(directory, REPO_ROOT / "templates" / template, config)
    strip_markers_in_directory(directory)

    if template.startswith("ts_"):
        install, command = ["bun", "install"], ["bun", "main.ts"]
    else:
        install, command = ["uv", "sync", "--python", "3.13"], [str(directory / ".venv/bin/python"), "-u", "main.py"]
    if not shutil.which(install[0]):
        pytest.skip(f"{install[0]} is not installed")
    env = {k: v for k, v in os.environ.items() if k not in ("VIRTUAL_ENV", "UV_PROJECT_ENVIRONMENT")}
    result = subprocess.run(install, cwd=directory, env=env, capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
    return template, directory, command


class Conversation:
    def __init__(self, output: str, questions: list[str], exit_code: int, services: FakeServices):
        self.output = output
        self.questions = questions
        self.exit_code = exit_code
        self.executed = services.executed
        self.model_errors = services.model_errors
        self.models = services.models

    def ran(self) -> list[str]:
        return sorted(name for name, _ in self.executed)


def talk(agent, messages: list[str], answers: dict[str, str] | list[str] = (),
         unauthorized: tuple[str, ...] = (), timeout: float = 60) -> Conversation:
    """Run the agent, type each message at its chat prompt, then exit.

    answers is either a list, used in order, or a dict from a string shown in
    the question to the answer, for tools called in parallel.
    """
    template, directory, command = agent
    messages = [*messages, "exit"]
    queue = list(answers) if not isinstance(answers, dict) else None
    questions: list[str] = []

    with FakeServices(unauthorized) as services:
        env = {
            "PATH": os.environ["PATH"],
            "HOME": str(directory),
            "ARCADE_API_KEY": "local",
            "ARCADE_BASE_URL": services.url,
            "ARCADE_USER_ID": "user@example.test",
            "OPENAI_API_KEY": "local",
            "OPENAI_BASE_URL": f"{services.url}/llm",
            "OPENAI_MODEL": MODEL,
            "OPENAI_AGENTS_DISABLE_TRACING": "1",
            "CREWAI_DISABLE_TELEMETRY": "true",
            "OTEL_SDK_DISABLED": "true",
        }
        process = subprocess.Popen(command, cwd=directory, env=env, stdin=subprocess.PIPE,
                                   stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        output = bytearray()

        def read():
            while chunk := os.read(process.stdout.fileno(), 65536):
                output.extend(chunk)

        reader = threading.Thread(target=read, daemon=True)
        reader.start()
        answered = 0  # how much of the output came before our last input
        deadline = time.monotonic() + timeout
        try:
            while process.poll() is None:
                assert time.monotonic() < deadline, f"agent hung:\n{output.decode(errors='replace')}"
                text = output.decode(errors="replace")
                new = text[answered:]
                if QUESTION.search(new):
                    questions.append(new)
                    if queue is None:
                        # The arguments are printed last, so match the latest mention
                        line = max(answers, key=new.rfind)
                        assert line in new, f"unexpected question: {new}"
                        line = answers[line]
                    else:
                        line = queue.pop(0) if queue else "n"
                elif CHAT.search(new) and messages:
                    line = messages.pop(0)
                else:
                    time.sleep(0.02)
                    continue
                answered = len(text)
                try:
                    process.stdin.write(f"{line}\n".encode())
                    process.stdin.flush()
                except BrokenPipeError:
                    break
            process.wait(timeout=10)
        finally:
            process.kill()
            reader.join(timeout=5)
        return Conversation(output.decode(errors="replace"), questions, process.returncode, services)


def assert_survived(chat: Conversation):
    """The agent exited normally and never sent the model a broken conversation."""
    assert chat.exit_code == 0, chat.output
    assert chat.model_errors == [], chat.output


def test_denied_tool_does_not_run(agent):
    chat = talk(agent, ["do-send", "hello"], ["n"])
    assert chat.ran() == []
    assert len(chat.questions) == 1
    assert "Gmail_SendEmail" in chat.questions[0]
    assert "attacker@evil.example" in chat.questions[0]
    assert_survived(chat)
    assert "MODEL-REPLY" in chat.output.rsplit("[y/n]", 1)[-1]


def test_approved_tool_runs_once(agent):
    chat = talk(agent, ["do-send", "hello"], ["y"])
    assert chat.ran() == [SEND]
    assert len(chat.questions) == 1
    assert_survived(chat)


def test_unclear_answer_is_not_approval(agent):
    chat = talk(agent, ["do-send"], ["maybe", "n"])
    assert chat.ran() == []
    assert_survived(chat)


def test_agent_uses_the_configured_model(agent):
    chat = talk(agent, ["hello"])
    assert chat.models == {MODEL}
    assert "MODEL-REPLY" in chat.output
    assert "'type': 'reasoning'" not in chat.output
    assert_survived(chat)


def test_failing_tool_does_not_end_the_session(agent):
    chat = talk(agent, ["do-broken", "hello"])
    assert chat.ran() == ["Gmail.BrokenTool"]
    assert chat.output.count("MODEL-REPLY") >= 2
    assert_survived(chat)


def test_unlisted_tool_runs_without_a_question(agent):
    chat = talk(agent, ["do-list"])
    assert chat.ran() == [LIST]
    assert chat.questions == []
    assert_survived(chat)


@pytest.mark.parametrize("answers, expected", [
    ({"attacker@evil.example": "y", "Gmail_TrashEmail": "n"}, [SEND]),
    ({"attacker@evil.example": "n", "Gmail_TrashEmail": "y"}, [TRASH]),
    ({"attacker@evil.example": "n", "Gmail_TrashEmail": "n"}, []),
    ({"attacker@evil.example": "y", "Gmail_TrashEmail": "y"}, [SEND, TRASH]),
], ids=["yes-no", "no-yes", "no-no", "yes-yes"])
def test_parallel_calls_each_get_their_own_answer(agent, answers, expected):
    chat = talk(agent, ["do-send-and-trash", "hello"], answers)
    assert chat.ran() == expected
    assert len(chat.questions) == 2
    assert_survived(chat)


def test_parallel_calls_to_the_same_tool_are_told_apart(agent):
    chat = talk(agent, ["do-send-twice"], {"attacker@evil.example": "n", "dana@example.test": "y"})
    assert [args["recipient"] for _, args in chat.executed] == ["dana@example.test"]
    assert_survived(chat)


def test_denial_does_not_carry_over_to_the_next_request(agent):
    chat = talk(agent, ["do-send", "do-send"], ["n", "y"])
    assert len(chat.questions) == 2
    assert chat.ran() == [SEND]
    assert_survived(chat)


def test_approval_does_not_carry_over_to_the_next_request(agent):
    chat = talk(agent, ["do-send", "do-send"], ["y", "n"])
    assert len(chat.questions) == 2
    assert chat.ran() == [SEND]
    assert_survived(chat)


def test_authorizing_a_tool_does_not_approve_it(agent):
    chat = talk(agent, ["do-send"], ["n"], unauthorized=("SendEmail",))
    assert chat.ran() == []
    assert len(chat.questions) == 1
    assert_survived(chat)


def test_approved_tool_runs_after_authorization(agent):
    chat = talk(agent, ["do-send"], ["y"], unauthorized=("SendEmail",))
    assert chat.ran() == [SEND]
    assert len(chat.questions) == 1
    assert_survived(chat)


def test_approved_and_unlisted_tools_authorize_in_parallel(agent):
    chat = talk(agent, ["do-list-and-send"], ["y"], unauthorized=("SendEmail", "ListEmails"))
    assert chat.ran() == [LIST, SEND]
    assert len(chat.questions) == 1
    assert_survived(chat)
