"""Helpers so the chat model follows this-turn database actions, not old replies."""

from __future__ import annotations

# Assistant lines that often contradict a fresh save/list in the same turn.
_MISLEADING_ASSISTANT_PHRASES = (
    "already saved",
    "already in",
    "was saved earlier",
    "was already",
    "in there",
    "in your notes",
    "in memory",
    "saved earlier",
    "got it saved",
    "should have saved",
    "no open tasks",
    "no tasks",
    "don't have any tasks",
    "do not have any tasks",
    "cannot look up",
    "can't look up",
    "can not look up",
)


def is_database_action_turn(extra_context: str) -> bool:
    if not extra_context.strip():
        return False
    markers = (
        "JUST NOW",
        "OPEN TASKS",
        "removed completed task",
        "set alarm",
        "SCHEDULED ALARMS",
        "Current local date and time",
        "Marked task",
        "Deleted ",
        "Could NOT save",
        "Could NOT find",
        "Relevant saved notes",
    )
    return any(m in extra_context for m in markers)


def filter_chat_history_for_action_turn(
    messages: list[dict[str, str]],
) -> list[dict[str, str]]:
    """
    Drop prior assistant messages that falsely claim saves/lists.
    Keeps user messages so context is not lost.
    """
    filtered: list[dict[str, str]] = []
    for msg in messages:
        if msg.get("role") != "assistant":
            filtered.append(msg)
            continue
        lower = (msg.get("content") or "").lower()
        if any(phrase in lower for phrase in _MISLEADING_ASSISTANT_PHRASES):
            continue
        filtered.append(msg)
    return filtered
