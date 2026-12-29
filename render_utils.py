import json
import re
from pathlib import Path
import shutil
import tempfile

from jinja2 import Environment, FileSystemLoader, meta, select_autoescape
from markupsafe import Markup
from rich.console import Console

console = Console()

# An agent uses one or both of these, so a config can leave either of them out
OPTIONAL_KEYS = {"arcade_tool_list", "arcade_toolkit_list"}
LIST_KEYS = OPTIONAL_KEYS | {"tools_with_human_confirmation"}


def python_literal(value) -> Markup:
    """Write a config value as a Python literal, with multi-line strings in triple quotes."""
    if not isinstance(value, str):
        return Markup(repr(value))
    if "\n" not in value:
        return Markup(json.dumps(value, ensure_ascii=False))
    text = value.replace("\\", "\\\\").replace("\r", "\\r").replace("\0", "\\x00")
    # Three quotes in a row, or one at the end, would close the string early
    text = re.sub(r'"(?=""|\Z)', r'\\"', text)
    return Markup(f'"""{text}"""')


def render_template(env: Environment, template_string: str, context: dict) -> str:
    """Render a template string with the given variables."""
    # Jinja would render a missing key as empty text, or as the bare name Undefined
    used_keys = meta.find_undeclared_variables(env.parse(template_string))
    missing = used_keys - context.keys() - OPTIONAL_KEYS
    if missing:
        raise ValueError(f"The config is missing {', '.join(sorted(missing))}")
    template = env.from_string(template_string)
    return template.render(context)


def write_template(path: Path, content: str) -> None:
    """Write content to a file."""
    # UTF-8 has no lone surrogates. They are written as \udXXX, which is also
    # how a Python string literal spells them.
    path.write_text(content, encoding="utf-8", errors="backslashreplace")


def create_ignore_pattern(
    include_evals: bool, is_community_or_official_toolkit: bool
) -> re.Pattern[str]:
    """Create an ignore pattern based on user preferences."""
    patterns = [
        "__pycache__",
        r"\.DS_Store",
        r"Thumbs\.db",
        r"\.git",
        r"\.svn",
        r"\.hg",
        r"\.vscode",
        r"\.idea",
        "build",
        "dist",
        r".*\.egg-info",
        r".*\.pyc",
        r".*\.pyo",
        r"tutorial.*",
    ]

    if not include_evals:
        patterns.append("evals")

    if not is_community_or_official_toolkit:
        patterns.extend([".ruff.toml", ".pre-commit-config.yaml"])
    else:
        patterns.extend(["README.md"])

    return re.compile(f"({'|'.join(patterns)})$")


def create_package(
    env: Environment,
    template_path: Path,
    output_path: Path,
    context: dict,
    ignore_pattern: re.Pattern[str],
) -> None:
    """Recursively create a new toolkit directory structure from jinja2 templates."""
    if ignore_pattern.match(template_path.name):
        return

    try:
        if template_path.is_dir():
            folder_name = render_template(env, template_path.name, context)
            new_dir_path = output_path / folder_name
            new_dir_path.mkdir(parents=True, exist_ok=True)

            for item in template_path.iterdir():
                create_package(env, item, new_dir_path, context, ignore_pattern)

        else:
            # Render the file name
            file_name = render_template(env, template_path.name, context)
            print(file_name)
            with open(template_path, encoding="utf-8") as f:
                content = f.read()
            # Render the file content
            content = render_template(env, content, context)

            write_template(output_path / file_name, content)
    except Exception as e:
        console.print(f"[red]Failed to create package: {e}[/red]")
        raise


def create_agent(output_directory: str, template_dir: Path, context: dict) -> None:
    """Create a new toolkit from a template with user input.

    If this fails to render, the output directory is left as it was.
    """
    for key in sorted(LIST_KEYS & context.keys()):
        if not isinstance(context[key], list):
            raise ValueError(f"{key} must be a list in the config, not {context[key]!r}")

    env = Environment(
        loader=FileSystemLoader(str(template_dir)),
        autoescape=select_autoescape(["html", "xml"]),
    )
    env.filters["python_literal"] = python_literal

    ignore_pattern = create_ignore_pattern(False, False)

    with tempfile.TemporaryDirectory() as temp_directory:
        # A new directory inside it, because the temporary one is private to this
        # user and copytree copies permissions
        rendered = Path(temp_directory) / "agent"
        rendered.mkdir()
        # Iterate over template_dir contents directly to avoid creating
        # a nested subdirectory with the template folder's name
        for item in template_dir.iterdir():
            create_package(env, item, rendered, context, ignore_pattern)
        shutil.copytree(rendered, output_directory, dirs_exist_ok=True)

    console.print(f"[green]Agent created successfully at '{output_directory}'.[/green]")
