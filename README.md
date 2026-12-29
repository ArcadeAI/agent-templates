# Arcade agent templates

CLI to scaffold agents from Jinja2 templates and JSON configs.

All generated agents use [Arcade](https://arcade.dev) as the tool runtime. Arcade handles auth and execution for external service integrations (Gmail, Slack, GitHub, etc.), so agents get tool access without managing OAuth flows or API keys directly.

## Structure

```
templates/             # Jinja2 templates (ts_langchain, python_openai_agents_sdk, etc.)
agent-configurations/  # JSON configs organized by template type
real_agents/           # Generated output
```

## Usage

```bash
python create_agent.py <config_path> [--template <name>] [--output-dir <path>]
```

Template is inferred from config's parent directory if not specified.

The `--output-dir` flag allows you to specify a custom output directory. If not provided, the agent will be created at `real_agents/<template>/<config_stem>/` where `<config_stem>` is the config filename without extension.

## Example

```bash
# Generate a ts_langchain agent from a config
python create_agent.py agent-configurations/ts_langchain/gmail-slack.json
```

This reads `gmail-slack.json`, applies values to the `ts_langchain` template, and outputs to `real_agents/ts_langchain/gmail-slack/`.

## Config Format

```json
{
  "arcade_tool_list": ["Gmail_ListEmails", "Gmail_SendEmail"],
  "arcade_toolkit_list": ["Slack", "gmail"],
  "tools_with_human_confirmation": ["Gmail_SendEmail"],
  "agent_name": "Gmail Agent",
  "agent_instruction": "Your system prompt here",
  "agent_description": "Short description"
}
```

Config keys become Jinja2 variables in templates. `arcade_tool_list` and `arcade_toolkit_list` are optional, and `ts_langchain` does not need `agent_name`. Rendering stops with an error if any other key that the template uses is missing, or if one of the three tool lists is not a list.

## Tests

The tests render and install each template, then drive the agent through its terminal prompts to check that tools in `tools_with_human_confirmation` only run after a "y". They use local stand-ins for Arcade and the model, so they need no API keys. You need `uv` and `bun`.

```bash
uv run --no-project --python 3.13 --with pytest --with pytest-xdist --with jinja2 --with rich pytest tests -n 6
```
