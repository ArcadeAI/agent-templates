"""Check that every rendered agent carries the license of this repository."""

import json
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

from render_utils import create_agent  # noqa: E402

TEMPLATES = sorted(path.name for path in (REPO_ROOT / "templates").iterdir() if path.is_dir())


@pytest.mark.parametrize("template", TEMPLATES)
def test_rendered_agent_has_the_license(template, tmp_path):
    config = sorted((REPO_ROOT / "agent-configurations" / template).glob("*.json"))[0]
    create_agent(tmp_path, REPO_ROOT / "templates" / template, json.loads(config.read_text()))
    assert (tmp_path / "LICENSE").read_bytes() == (REPO_ROOT / "LICENSE").read_bytes()
