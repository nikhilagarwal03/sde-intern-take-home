"""Centralized, enumeration-safe authorization layer (DEC-010)."""

from dataclasses import dataclass
from typing import Any

from app.errors import ToolError
from app.schemas import RoleType
from app.store import DataStore


@dataclass(frozen=True)
class AuthContext:
    """Resolved caller identity and authorized student scope for a single request."""

    caller_id: str
    role: RoleType
    authorized_student_ids: frozenset[str]


def build_auth_context(store: DataStore, caller_id: str, role: RoleType) -> AuthContext:
    """Validate caller_id against role and build their authorized student ID set."""
    if role == "teen":
        if caller_id not in store.students_by_id:
            raise ToolError("forbidden", "Caller is not authorized.")
        return AuthContext(caller_id=caller_id, role=role, authorized_student_ids=frozenset({caller_id}))

    if role == "parent":
        if caller_id not in store.parents_by_id:
            raise ToolError("forbidden", "Caller is not authorized.")
        linked = store.parent_to_students.get(caller_id, set())
        return AuthContext(caller_id=caller_id, role=role, authorized_student_ids=frozenset(linked))

    if role == "coach":
        if caller_id not in store.coaches_by_id:
            raise ToolError("forbidden", "Caller is not authorized.")
        assigned = store.coach_to_students.get(caller_id, set())
        return AuthContext(caller_id=caller_id, role=role, authorized_student_ids=frozenset(assigned))

    raise ToolError("invalid_request", f"Unsupported role: {role!r}")


def authorize_student(ctx: AuthContext, student_id: str) -> str:
    """Scope-first check: return student_id if authorized, else always raise forbidden (DEC-010)."""
    if student_id not in ctx.authorized_student_ids:
        raise ToolError("forbidden", "Caller is not authorized to access this student.")
    return student_id


def authorize_session(ctx: AuthContext, store: DataStore, session_id: str) -> dict[str, Any]:
    """Scope-first session lookup: never reveals sessions outside the caller's authorized scope."""
    matches: list[dict[str, Any]] = []
    for sid in ctx.authorized_student_ids:
        for rec in store.sessions_by_student.get(sid, []):
            if rec["session_id"] == session_id:
                matches.append(rec)

    if not matches:
        raise ToolError("forbidden", "Caller is not authorized to access this session.")

    if session_id in store.conflicting_session_ids or len(matches) > 1:
        raise ToolError(
            "needs_clarification",
            f"Multiple conflicting records found for session '{session_id}'.",
        )

    return matches[0]


def filter_faqs_for_role(ctx: AuthContext, faqs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Hide internal FAQs from teen and parent callers; allow them for coaches (DEC-007)."""
    if ctx.role == "coach":
        return list(faqs)
    return [faq for faq in faqs if faq.get("audience") != "internal"]
