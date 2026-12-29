"""Check that config values reach the rendered py_crewai agent as plain data."""

import ast
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

from render_utils import create_agent  # noqa: E402

AWKWARD_VALUES = {
    "plain": "Gmail_Agent",
    "double-quote": 'say "hi"',
    "single-quote": "it's",
    "triple-quotes": 'a """ b \'\'\' c',
    "many-quotes": '"' * 7,
    "ends-with-quote": 'a\n"',
    "backslashes": r"C:\new\table \" \u0041 \N{DASH}",
    "ends-with-backslash": "a\nb\\",
    "newlines": "one\ntwo\r\nthree\rfour\n",
    "unicode": "caf\u00e9 \U0001f600 \u2028 \x7f",
    "markup": "</script> <b>&amp;</b> {{ x }} {% y %} ${z} `w`",
    "closes-string": 'a"\nMARKER = 1\n"',
    "closes-triple-quoted-string": 'a\n"""\nMARKER = 1\n"""',
}


def render_globals(tmp_path, **config) -> list[ast.stmt]:
    create_agent(tmp_path, REPO_ROOT / "templates" / "py_crewai", config)
    return ast.parse((tmp_path / "globals.py").read_text(encoding="utf-8")).body


@pytest.mark.parametrize("value", AWKWARD_VALUES.values(), ids=AWKWARD_VALUES)
@pytest.mark.parametrize("wrap", [lambda value: [value], lambda value: value], ids=["list", "string"])
def test_config_values_are_rendered_as_data(value, wrap, tmp_path):
    body = render_globals(
        tmp_path,
        arcade_tool_list=wrap(value),
        arcade_toolkit_list=wrap(value),
        tools_with_human_confirmation=wrap(value),
        agent_instruction=value,
        agent_name=value,
    )
    assert [ast.unparse(node.targets[0]) if isinstance(node, ast.Assign) else type(node).__name__
            for node in body] == [
        "ImportFrom", "Import", "Expr", "ARCADE_USER_ID", "TOOLS", "MCP_SERVERS", "TOOL_LIMIT", "MODEL",
        "AGENT_GOAL", "AGENT_BACKSTORY", "AGENT_NAME", "ENFORCE_HUMAN_CONFIRMATION",
    ]
    values = {node.targets[0].id: node.value for node in body if isinstance(node, ast.Assign)}
    assert ast.literal_eval(values["AGENT_NAME"]) == value
    assert ast.literal_eval(values["AGENT_BACKSTORY"]) == f"\n{value}\n"
    for name in ("TOOLS", "MCP_SERVERS", "ENFORCE_HUMAN_CONFIRMATION"):
        assert ast.literal_eval(values[name]) == wrap(value)
