"""Check that config values reach the tutorial as text, not as template code."""

import json
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

from tutorial_renderer import render_tutorial  # noqa: E402

TEMPLATE_DIR = REPO_ROOT / "templates" / "ts_langchain"
CONFIG = REPO_ROOT / "agent-configurations" / "ts_langchain" / "ts-langchain-Gmail.json"


@pytest.mark.parametrize("text", [
    "{{ 7*7 }}",
    "{{ user_name }}",
    "{% unknown_tag %}",
    "{# a comment #}",
    "{ literal } {{ braces",
    "{{ _snippets[0] }}",
    "{{ _snippets[0] | safe }}",
])
def test_template_syntax_in_a_config_value_is_kept_verbatim(text, tmp_path):
    config = json.loads(CONFIG.read_text())
    config["agent_instruction"] = f"Start {text} end"
    tutorial = render_tutorial(TEMPLATE_DIR, tmp_path / "agent", config)
    assert f"Start {text} end" in tutorial


def test_code_blocks_are_not_html_escaped(tmp_path):
    config = json.loads(CONFIG.read_text())
    tutorial = render_tutorial(TEMPLATE_DIR, tmp_path / "agent", config)
    assert 'from "./tools";' in tutorial


def test_snippet_tag_inside_a_raw_block_is_an_error(tmp_path):
    (tmp_path / "main.ts").write_text("// [snippet:x]\ncode();\n// [/snippet:x]\n")
    tutorial = tmp_path / "tutorial.md"

    tutorial.write_text('{% raw %}{{ text }}{% endraw %} {% snippet "main.ts" name="x" %}')
    assert "code();" in render_tutorial(tmp_path, tmp_path, {})

    tutorial.write_text('{% raw %}{% snippet "main.ts" name="x" %}{% endraw %}')
    with pytest.raises(ValueError, match="raw block"):
        render_tutorial(tmp_path, tmp_path, {})
