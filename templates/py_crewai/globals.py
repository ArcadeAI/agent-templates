# [snippet:config]
from dotenv import load_dotenv
import os

# Load environment variables
load_dotenv()

ARCADE_USER_ID = os.getenv("ARCADE_USER_ID")
{%- if arcade_tool_list %}
TOOLS = {{ arcade_tool_list | python_literal }}
{%- else %}
TOOLS = None
{%- endif %}
{%- if arcade_toolkit_list %}
MCP_SERVERS = {{ arcade_toolkit_list | python_literal }}
{%- else %}
MCP_SERVERS = None
{%- endif %}
TOOL_LIMIT = 30
MODEL = os.getenv("OPENAI_MODEL", "openai/gpt-5-mini")
AGENT_GOAL = "Help the user with all their requests"
AGENT_BACKSTORY = {{ ("\n" ~ agent_instruction ~ "\n") | python_literal }}
AGENT_NAME = {{ agent_name | python_literal }}
ENFORCE_HUMAN_CONFIRMATION = {{ tools_with_human_confirmation | python_literal }}
# [/snippet:config]
