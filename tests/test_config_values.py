"""Check that config values reach the rendered agents as plain data."""

import ast
import json
import re
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

from render_utils import create_agent  # noqa: E402

# Each Python template, with the name it gives the prompt
PYTHON_TEMPLATES = {
    "py_crewai": "AGENT_BACKSTORY",
    "py_google_adk": "SYSTEM_PROMPT",
    "py_langchain": "SYSTEM_PROMPT",
    "py_openai_agents_sdk": "SYSTEM_PROMPT",
}

AWKWARD_VALUES = {
    "double-quote": 'say "hi"',
    "single-quote": "it's",
    "triple-quotes": 'a """ b \'\'\' c',
    "many-quotes": '"' * 7,
    "ends-with-quote": 'a\n"',
    "backslashes": r"C:\new\table \" \u0041 \N{DASH}",
    "ends-with-backslash": "a\nb\\",
    "newlines": "one\ntwo\r\nthree\rfour\n",
    "unicode": "caf\u00e9 \U0001f600 \u2028 \x7f \U000e0001",
    "markup": "</script> <b>&amp;</b> {{ x }} {% y %} ${z} `w`",
    "closes-string": 'a"\nMARKER = 1\n"',
    "closes-triple-quoted-string": 'a\n"""\nMARKER = 1\n"""',
    "statement": "0\nMARKER = 1",
    "nul": "a\x001",
    "lone-surrogates": "\ud800 \\\udfff",
}

TOOL_LISTS = ["arcade_tool_list", "arcade_toolkit_list", "tools_with_human_confirmation"]

awkward_values = pytest.mark.parametrize("value", AWKWARD_VALUES.values(), ids=AWKWARD_VALUES)
every_template = pytest.mark.parametrize("template", [*PYTHON_TEMPLATES, "ts_langchain"])


def config(value) -> dict:
    return {
        **{key: [value] for key in TOOL_LISTS},
        "agent_instruction": value,
        "agent_description": value,
        "agent_name": value,
    }


def render(template, directory, configuration) -> Path:
    create_agent(directory, REPO_ROOT / "templates" / template, configuration)
    return directory


def python_statements(directory) -> tuple[list[str], dict[str, ast.expr]]:
    """The kind of each statement in globals.py, and the expression assigned to each name."""
    body = ast.parse((directory / "globals.py").read_text(encoding="utf-8")).body
    assigned = {node.targets[0].id: node.value for node in body if isinstance(node, ast.Assign)}
    return [ast.unparse(node.targets[0]) if isinstance(node, ast.Assign) else type(node).__name__
            for node in body], assigned


@pytest.mark.parametrize("template", PYTHON_TEMPLATES)
@awkward_values
def test_python_config_values_are_data(template, value, tmp_path):
    expected, _ = python_statements(render(template, tmp_path / "plain", config("plain")))
    statements, assigned = python_statements(render(template, tmp_path / "awkward", config(value)))
    assert statements == expected
    assert ast.literal_eval(assigned["AGENT_NAME"]) == value
    assert ast.literal_eval(assigned[PYTHON_TEMPLATES[template]]) == f"\n{value}\n"
    for name in ("TOOLS", "MCP_SERVERS", "ENFORCE_HUMAN_CONFIRMATION"):
        assert ast.literal_eval(assigned[name]) == [value]


def typescript_source(directory) -> tuple[str, dict[str, str]]:
    """The source without its config values, and the source of each of those values."""
    source = (directory / "main.ts").read_text(encoding="utf-8") + (directory / "tools.ts").read_text(encoding="utf-8")
    pattern = re.compile(r"^const (toolkits|isolatedTools|systemPrompt|TOOLS_WITH_APPROVAL) *= *(.*?);?$", re.MULTILINE)
    return pattern.sub(r"\1", source), dict(pattern.findall(source))


@awkward_values
def test_typescript_config_values_are_data(value, tmp_path):
    expected, _ = typescript_source(render("ts_langchain", tmp_path / "plain", config("plain")))
    source, literals = typescript_source(render("ts_langchain", tmp_path / "awkward", config(value)))
    assert source == expected
    # JSON means the same in TypeScript
    assert {name: json.loads(literal) for name, literal in literals.items()} == {
        "toolkits": [value],
        "isolatedTools": [value],
        "systemPrompt": value,
        "TOOLS_WITH_APPROVAL": [value],
    }


@pytest.mark.parametrize("template, key", [
    *((template, "agent_name") for template in PYTHON_TEMPLATES),
    *((template, key) for template in [*PYTHON_TEMPLATES, "ts_langchain"]
      for key in ("agent_instruction", "tools_with_human_confirmation")),
])
def test_missing_key_is_named(template, key, tmp_path):
    configuration = config("plain")
    del configuration[key]
    with pytest.raises(ValueError, match=f"missing {key}$"):
        render(template, tmp_path / "agent", configuration)


@every_template
def test_only_one_kind_of_tool_list_is_needed(template, tmp_path):
    for key in ("arcade_tool_list", "arcade_toolkit_list"):
        configuration = config("plain")
        del configuration[key]
        render(template, tmp_path / key, configuration)


@every_template
@pytest.mark.parametrize("key", TOOL_LISTS)
def test_tool_list_must_be_a_list(template, key, tmp_path):
    with pytest.raises(ValueError, match=f"{key} must be a list"):
        render(template, tmp_path / "agent", {**config("plain"), key: "Gmail"})
