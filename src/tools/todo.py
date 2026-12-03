"""``todo``: the plan the model keeps for itself.

Long tasks fail by losing the thread, not by getting a step wrong. Writing the
steps down makes the loss visible: the list is sent back after every update, so
an item left ``in_progress`` is an item the model has to account for.

The whole list is replaced on every call. An incremental API would need ids, and
ids are something a model invents badly -- it is far easier to restate five lines
than to keep a reference to line three.
"""

from __future__ import annotations

from contracts.chat import ToolSpec
from contracts.errors import ToolError
from tools.base import Tool, ToolContext

__all__ = ["todo_tool"]


#: How a list reads back. The marker is the whole point: `[~]` means unfinished.
_MARKS = {"pending": " ", "in_progress": "~", "completed": "x"}

_SCHEMA = {
    "type": "object",
    "properties": {
        "todos": {
            "type": "array",
            "description": (
                "The complete list, replacing the previous one. Send an empty "
                "list to clear it."
            ),
            "items": {
                "type": "object",
                "properties": {
                    "content": {
                        "type": "string",
                        "description": "One step, in the imperative.",
                    },
                    "status": {
                        "type": "string",
                        "enum": list(_MARKS),
                    },
                },
                "required": ["content", "status"],
            },
        }
    },
    "required": ["todos"],
}


def todo_tool(ctx: ToolContext) -> Tool:
    #: The current plan. Lives with the tool, which lives with the session, so a
    #: turn can read what an earlier turn wrote down.
    plan: list[dict[str, str]] = []

    def handler(todos: list[dict[str, str]]) -> str:
        for item in todos:
            if item.get("status") not in _MARKS:
                raise ToolError(
                    f"unknown status {item.get('status')!r}; "
                    f"use one of {sorted(_MARKS)}"
                )

        plan[:] = todos
        return render(plan)

    return Tool(
        spec=ToolSpec(
            name="todo",
            description=(
                "Write down the steps of a task and their state. Call it again "
                "with the whole list after each step finishes. Use it when a "
                "task takes more than a couple of tool calls."
            ),
            parameters=_SCHEMA,
        ),
        handler=handler,
    )


def render(todos: list[dict[str, str]]) -> str:
    """The list as the model reads it back."""
    if not todos:
        return "todo list cleared"

    lines = [
        f"[{_MARKS[item['status']]}] {number}. {item['content']}"
        for number, item in enumerate(todos, start=1)
    ]
    done = sum(1 for item in todos if item["status"] == "completed")
    lines.append(f"\n{done}/{len(todos)} done")
    return "\n".join(lines)
