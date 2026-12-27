"""Arcade <-> CrewAI tool adapter.

Fetches tool definitions from the Arcade platform and wraps them as CrewAI
BaseTool instances so they can be passed directly to a CrewAI Agent.
"""

from pprint import pp
from threading import Lock
from typing import Any

from arcadepy import Arcade
from arcadepy.types import ToolDefinition
from crewai.tools import BaseTool
from pydantic import BaseModel, Field, create_model

import globals

# CrewAI can run tools in parallel threads. Whoever holds this lock has the
# terminal, so nothing is printed over a question that is waiting for an answer
_terminal_lock = Lock()


TYPE_MAP: dict[str, type] = {
    "string": str,
    "number": float,
    "integer": int,
    "boolean": bool,
    "array": list,
    "json": dict,
}


def _python_type(val_type: str) -> type:
    t = TYPE_MAP.get(val_type)
    if t is None:
        raise ValueError(f"Unsupported Arcade value type: {val_type}")
    return t


def _build_args_model(tool_def: ToolDefinition) -> type[BaseModel]:
    fields: dict[str, Any] = {}
    for param in tool_def.input.parameters or []:
        param_type = _python_type(param.value_schema.val_type)
        if param_type is list and param.value_schema.inner_val_type:
            inner = _python_type(param.value_schema.inner_val_type)
            param_type = list[inner]  # type: ignore[valid-type]
        default = ... if param.required else None
        if not param.required:
            # CrewAI makes the LLM fill in every argument, so let it answer null
            param_type = param_type | None
        fields[param.name] = (
            param_type,
            Field(default=default, description=param.description or ""),
        )
    return create_model(f"{tool_def.name}Input", **fields)


def _say(message: str) -> None:
    with _terminal_lock:
        print(message)


def _never_cache(_args: Any = None, _result: Any = None) -> bool:
    return False


def _user_confirms(tool_name: str, tool_input: dict[str, Any]) -> bool:
    """Ask the user to approve a specific tool call."""
    with _terminal_lock:
        print("\nThe agent requires permission:\n"
              f"I'm about to call {tool_name} with these arguments:")
        pp(tool_input)
        answer = input("Your response [y/n]: ").strip().lower()
        while answer not in ("y", "n"):
            answer = input("Your response (must be either y or n): ").strip().lower()
        return answer == "y"


class ArcadeTool(BaseTool):
    """A CrewAI tool backed by an Arcade tool definition."""

    name: str
    description: str
    args_schema: type[BaseModel]

    # Internal fields (not exposed to CrewAI)
    arcade_tool_name: str = ""
    user_id: str = ""
    _client: Arcade | None = None

    def _auth_tool(self):
        auth = self._client.tools.authorize(
            tool_name=self.arcade_tool_name,
            user_id=self.user_id,
        )
        if auth.status != "completed":
            _say(f"Authorization required. Visit: {auth.url}")
            self._client.auth.wait_for_completion(auth)

    def _run(self, **kwargs: Any) -> str:
        if self._client is None:
            self._client = Arcade()

        # Filter out None values to avoid passing unset optional parameters
        kwargs = {k: v for k, v in kwargs.items() if v is not None}

        if self.name in globals.ENFORCE_HUMAN_CONFIRMATION and not _user_confirms(self.name, kwargs):
            return (f"The user denied permission to call {self.name}"
                    " with these arguments. The tool did not run.")

        self._auth_tool()

        _say(f"Calling {self.arcade_tool_name}...")

        result = self._client.tools.execute(
            tool_name=self.arcade_tool_name,
            input=kwargs,
            user_id=self.user_id,
        )

        if not result.success:
            return f"Tool error: {result.output.error.message}"

        _say(f"Call to {self.arcade_tool_name} successful, the agent will now process the result...")
        return result.output.value


# [snippet:get_arcade_tools]
def get_arcade_tools(
    client: Arcade,
    *,
    tools: list[str] | None = None,
    mcp_servers: list[str] | None = None,
    user_id: str = "",
) -> list[ArcadeTool]:
    """Fetch Arcade tool definitions and return them as CrewAI tools.

    Args:
        client:   A *synchronous* Arcade client.
        tools:    Specific tool names, e.g. ["Google.ListEmails"].
        mcp_servers: Toolkit names, e.g. ["Google"].
        user_id:  User ID forwarded for authorization & execution.
    """
    if not tools and not mcp_servers:
        raise ValueError("Provide at least one tool name or toolkit name")

    definitions: list[ToolDefinition] = []

    if tools:
        for name in tools:
            definitions.append(client.tools.get(name=name))

    if mcp_servers:
        for tk in mcp_servers:
            page = client.tools.list(toolkit=tk)
            definitions.extend(page.items)

    result: list[ArcadeTool] = []
    for defn in definitions:
        sanitized_name = defn.qualified_name.replace(".", "_")
        t = ArcadeTool(
            client=client,
            name=sanitized_name,
            description=defn.description,
            args_schema=_build_args_model(defn),
            arcade_tool_name=defn.qualified_name,
            user_id=user_id,
        )
        if sanitized_name in globals.ENFORCE_HUMAN_CONFIRMATION:
            # Never answer a repeated call from CrewAI's cache: the user has to
            # be asked again, and the tool has to run
            t.cache_function = _never_cache
        result.append(t)

    return result
# [/snippet:get_arcade_tools]
