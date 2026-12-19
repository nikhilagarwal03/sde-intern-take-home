"""Tool registry mapping tool names to handler functions."""

from typing import Any, Callable

from app.auth import AuthContext
from app.store import DataStore
from app.tools.action_tools import escalate_to_coach, log_feedback, reschedule_session
from app.tools.read_tools import (
    get_progress,
    get_roadmap,
    list_sessions,
    list_students,
    search_faqs,
)

ToolHandler = Callable[[AuthContext, DataStore, dict[str, Any]], dict[str, Any]]

TOOL_REGISTRY: dict[str, ToolHandler] = {
    "list_students": list_students,
    "get_roadmap": get_roadmap,
    "list_sessions": list_sessions,
    "get_progress": get_progress,
    "search_faqs": search_faqs,
    "reschedule_session": reschedule_session,
    "escalate_to_coach": escalate_to_coach,
    "log_feedback": log_feedback,
}
