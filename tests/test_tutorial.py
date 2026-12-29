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
])
def test_template_syntax_in_a_config_value_is_kept_verbatim(text, tmp_path):
    config = json.loads(CONFIG.read_text())
    config["agent_instruction"] = f"Start {text} end"
    tutorial = render_tutorial(TEMPLATE_DIR, tmp_path / "agent", config)
    assert f"Start {text} end" in tutorial
