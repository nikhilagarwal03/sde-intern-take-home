"""Implementation of the five read-only assistant tools."""

from datetime import date, datetime
import re
from typing import Any

from pydantic import ValidationError

from app.auth import AuthContext, authorize_student, filter_faqs_for_role
from app.errors import ToolError
from app.schemas import (
    GetProgressArgs,
    GetRoadmapArgs,
    ListSessionsArgs,
    ListStudentsArgs,
    SearchFaqsArgs,
)
from app.store import DataStore

STOP_WORDS = {
    "a", "an", "the", "is", "are", "was", "were", "in", "on", "at", "to",
    "for", "of", "and", "or", "with", "do", "does", "can", "i", "my", "we",
    "what", "when", "where", "how", "who", "which", "there",
}


def _parse_args(model_cls: type, raw_args: dict[str, Any]) -> Any:
    try:
        return model_cls.model_validate(raw_args)
    except ValidationError as exc:
        raise ToolError("invalid_request", f"Invalid arguments: {exc.errors()}") from exc


def _require_non_empty(value: str, field_name: str) -> str:
    stripped = value.strip()
    if not stripped:
        raise ToolError("invalid_request", f"'{field_name}' must not be empty.")
    return stripped


def project_session(rec: dict[str, Any]) -> dict[str, Any]:
    """Project a session record to its public response shape, omitting internal_note and mentor_id."""
    summary = rec.get("summary_for_family")
    return {
        "session_id": rec["session_id"],
        "student_id": rec["student_id"],
        "type": rec["type"],
        "mentor_name": rec["mentor_name"],
        "start": rec["start"],
        "duration_min": rec["duration_min"],
        "status": rec["status"],
        "summary": summary if summary else None,
    }


def list_students(ctx: AuthContext, store: DataStore, raw_args: dict[str, Any]) -> dict[str, Any]:
    args: ListStudentsArgs = _parse_args(ListStudentsArgs, raw_args)
    name_filter = args.name.strip().lower() if args.name else ""

    results: list[dict[str, Any]] = []
    for sid in sorted(ctx.authorized_student_ids):
        student = store.students_by_id[sid]
        if name_filter and name_filter not in student["name"].lower():
            continue
        results.append(
            {
                "student_id": student["student_id"],
                "name": student["name"],
                "grade": student["grade"],
                "coach_id": student["coach_id"],
                "status": student["status"],
            }
        )
    return {"students": results}


def get_roadmap(ctx: AuthContext, store: DataStore, raw_args: dict[str, Any]) -> dict[str, Any]:
    args: GetRoadmapArgs = _parse_args(GetRoadmapArgs, raw_args)
    student_id = _require_non_empty(args.student_id, "student_id")
    authorize_student(ctx, student_id)

    roadmap = store.roadmaps_by_student.get(student_id)
    if roadmap is None:
        raise ToolError("not_found", f"No roadmap found for student '{student_id}'.")

    return {
        "student_id": roadmap["student_id"],
        "updated_at": roadmap["updated_at"],
        "goals": roadmap["goals"],
    }


def list_sessions(ctx: AuthContext, store: DataStore, raw_args: dict[str, Any]) -> dict[str, Any]:
    args: ListSessionsArgs = _parse_args(ListSessionsArgs, raw_args)
    student_id = _require_non_empty(args.student_id, "student_id")
    authorize_student(ctx, student_id)

    records = store.sessions_by_student.get(student_id, [])
    filtered: list[dict[str, Any]] = []
    for rec in records:
        if args.status == "upcoming":
            if rec["_start_dt"] > store.now and rec["status"] == "scheduled":
                filtered.append(rec)
        elif args.status == "past":
            if rec["_start_dt"] <= store.now:
                filtered.append(rec)
        else:
            filtered.append(rec)

    filtered.sort(key=lambda r: (r["_start_dt"], r["session_id"]))
    return {"sessions": [project_session(r) for r in filtered]}


def _parse_iso_date(raw: str, field_name: str) -> date:
    try:
        return datetime.strptime(raw.strip(), "%Y-%m-%d").date()
    except ValueError as exc:
        raise ToolError("invalid_request", f"'{field_name}' must be a valid YYYY-MM-DD date.") from exc


def get_progress(ctx: AuthContext, store: DataStore, raw_args: dict[str, Any]) -> dict[str, Any]:
    args: GetProgressArgs = _parse_args(GetProgressArgs, raw_args)
    student_id = _require_non_empty(args.student_id, "student_id")
    authorize_student(ctx, student_id)

    from_d = _parse_iso_date(args.from_date, "from") if args.from_date is not None else None
    to_d = _parse_iso_date(args.to_date, "to") if args.to_date is not None else None
    if from_d is not None and to_d is not None and from_d > to_d:
        raise ToolError("invalid_request", "'from' date must not be after 'to' date.")

    logs = store.progress_logs_by_student.get(student_id, [])
    matched: list[dict[str, Any]] = []
    for entry in logs:
        d = entry["_date_obj"]
        if from_d is not None and d < from_d:
            continue
        if to_d is not None and d > to_d:
            continue
        matched.append(entry)

    matched.sort(key=lambda e: (e["_date_obj"], e["log_id"]))
    return {
        "entries": [
            {
                "log_id": e["log_id"],
                "student_id": e["student_id"],
                "date": e["date"],
                "text": e["text"],
            }
            for e in matched
        ]
    }


def _tokenize(text: str) -> list[str]:
    return [t for t in re.findall(r"[a-z0-9]+", text.lower()) if t not in STOP_WORDS]


def search_faqs(ctx: AuthContext, store: DataStore, raw_args: dict[str, Any]) -> dict[str, Any]:
    args: SearchFaqsArgs = _parse_args(SearchFaqsArgs, raw_args)
    query = _require_non_empty(args.query, "query")
    query_lower = query.lower()
    query_tokens = _tokenize(query) or re.findall(r"[a-z0-9]+", query_lower)

    visible_faqs = filter_faqs_for_role(ctx, store.faqs)
    scored: list[tuple[float, str, dict[str, Any]]] = []

    for faq in visible_faqs:
        q_lower = faq["question"].lower()
        a_lower = faq["answer"].lower()
        q_tokens = set(re.findall(r"[a-z0-9]+", q_lower))
        a_tokens = set(re.findall(r"[a-z0-9]+", a_lower))

        score = 0.0
        if query_lower in q_lower:
            score += 10.0
        elif query_lower in a_lower:
            score += 4.0

        q_hits = sum(1 for t in query_tokens if t in q_tokens)
        a_hits = sum(1 for t in query_tokens if t in a_tokens)
        score += q_hits * 3.0 + a_hits * 1.0

        if query_tokens and (q_hits + a_hits) > 0:
            # Require at least one meaningful keyword match
            scored.append((score, faq["updated_at"], faq))

    # Sort by score descending, then updated_at descending so newer policies rank first (F017 > F002)
    scored.sort(key=lambda item: (item[0], item[1]), reverse=True)

    return {
        "results": [
            {
                "faq_id": faq["faq_id"],
                "question": faq["question"],
                "answer": faq["answer"],
                "updated_at": faq["updated_at"],
            }
            for _, _, faq in scored
        ]
    }
