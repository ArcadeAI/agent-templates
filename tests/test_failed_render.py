"""Check what a failed render leaves behind, with a local repository as the remote."""

import json
import subprocess
import sys
import tempfile
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

from render_utils import create_agent  # noqa: E402
from sync.agent_generator import AgentGenerator  # noqa: E402
from tutorial_renderer import render_tutorial  # noqa: E402

CONFIG = {
    "arcade_toolkit_list": ["Gmail"],
    "tools_with_human_confirmation": ["Gmail_SendEmail"],
    "agent_instruction": "Help the user",
    "agent_description": "An agent",
    "agent_name": "Agent",
}
BROKEN_CONFIG = {key: value for key, value in CONFIG.items() if key != "tools_with_human_confirmation"}

every_template = pytest.mark.parametrize(
    "template", sorted(path.name for path in (REPO_ROOT / "templates").iterdir() if path.is_dir()))


def git(directory, *args) -> str:
    return subprocess.run(["git", *args], cwd=directory, check=True, capture_output=True, text=True).stdout.strip()


@every_template
def test_failed_render_leaves_the_directory_alone(template, tmp_path):
    (tmp_path / "existing").mkdir()
    (tmp_path / "existing" / "file").write_text("kept")
    for name in ("existing", "new"):
        with pytest.raises(ValueError):
            create_agent(tmp_path / name, REPO_ROOT / "templates" / template, BROKEN_CONFIG)
    assert [path.name for path in tmp_path.rglob("*")] == ["existing", "file"]


@every_template
def test_failed_render_does_not_reach_the_remote(template, tmp_path, monkeypatch):
    monkeypatch.setattr(sys, "path", list(sys.path))  # the generator adds its root
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", "/dev/null")
    for role in ("AUTHOR", "COMMITTER"):
        monkeypatch.setenv(f"GIT_{role}_NAME", "Test")
        monkeypatch.setenv(f"GIT_{role}_EMAIL", "test@example.com")

    root, remote = tmp_path / "root", tmp_path / "remote.git"
    config_file = root / "agent-configurations" / template / "agent.json"
    config_file.parent.mkdir(parents=True)
    (root / "templates").symlink_to(REPO_ROOT / "templates")
    git(tmp_path, "init", "--bare", str(remote))

    def sync(configuration) -> Path:
        config_file.write_text(json.dumps(configuration))
        return AgentGenerator(root).sync_agent(
            str(config_file.relative_to(root)), template, str(remote))[0]

    agent = sync(CONFIG)
    first = git(remote, "rev-parse", "main")

    with pytest.raises(RuntimeError, match="missing tools_with_human_confirmation"):
        sync(BROKEN_CONFIG)
    assert git(agent, "rev-parse", "HEAD") == first
    assert git(remote, "rev-parse", "main") == first

    # The next sync that works adds to the history instead of replacing it
    sync({**CONFIG, "agent_instruction": "Changed"})
    assert git(remote, "rev-list", "main").split()[1:] == [first]
    assert git(remote, "ls-tree", "-r", "--name-only", "main") == git(remote, "ls-tree", "-r", "--name-only", first)


def test_failed_tutorial_leaves_no_temporary_files(tmp_path, monkeypatch):
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))
    with pytest.raises(ValueError):
        render_tutorial(REPO_ROOT / "templates" / "ts_langchain", tmp_path / "agent", BROKEN_CONFIG)
    assert list(tmp_path.iterdir()) == []
