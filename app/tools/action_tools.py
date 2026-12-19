"""Implementation of the three action tools with write-before-mutate safety."""

from datetime import timedelta
from typing import Any

from pydantic import ValidationError

from app.auth import AuthContext, authorize_session, authorize_student
from app.errors import ToolError
from app.schemas import EscalateToCoachArgs, LogFeedbackArgs, RescheduleSessionArgs
from app.store import DataStore, parse_aware_datetime
from app.tools.read_tools import project_session

RESCHEDULE_NOTICE = timedelta(hours=12)
MAX_RESCHEDULES_PER_MONTH = 3
MAX_FEEDBACK_LENGTH = 2000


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


def reschedule_session(ctx: AuthContext, store: DataStore, raw_args: dict[str, Any]) -> dict[str, Any]:
    args: RescheduleSessionArgs = _parse_args(RescheduleSessionArgs, raw_args)
    session_id = _require_non_empty(args.session_id, "session_id")
    new_datetime_str = _require_non_empty(args.new_datetime, "new_datetime")

    session = authorize_session(ctx, store, session_id)

    if session["status"] != "scheduled":
        raise ToolError(
            "invalid_request",
            f"Session '{session_id}' has status '{session['status']}' and cannot be rescheduled.",
        )

    if session["_start_dt"] <= store.now:
        raise ToolError(
            "invalid_request",
            f"Session '{session_id}' is in the past and cannot be rescheduled.",
        )

    if (session["_start_dt"] - store.now) < RESCHEDULE_NOTICE:
        raise ToolError(
            "invalid_request",
            "Sessions must be rescheduled with at least 12 hours' notice.",
        )

    try:
        new_dt = parse_aware_datetime(new_datetime_str)
    except ValueError as exc:
        raise ToolError("invalid_request", f"Invalid new_datetime: {exc}") from exc

    if new_dt <= store.now:
        raise ToolError("invalid_request", "new_datetime must be in the future.")

    student_id = session["student_id"]
    month_key = (student_id, store.now.strftime("%Y-%m"))
    if store.reschedule_counts[month_key] >= MAX_RESCHEDULES_PER_MONTH:
        raise ToolError(
            "invalid_request",
            "Maximum of 3 reschedules per month reached for this student.",
        )

    log_entry = {
        "timestamp": store.now.isoformat(),
        "tool": "reschedule_session",
        "caller_id": ctx.caller_id,
        "role": ctx.role,
        "args": {"session_id": session_id, "new_datetime": new_datetime_str},
        "result": {
            "session_id": session_id,
            "student_id": student_id,
            "old_start": session["start"],
            "new_start": new_datetime_str,
        },
    }

    # Write-before-mutate: if log write fails, memory remains unchanged
    store.append_action(log_entry)
    session["start"] = new_datetime_str
    session["_start_dt"] = new_dt
    store.reschedule_counts[month_key] += 1

    return {"session": project_session(session)}


def escalate_to_coach(ctx: AuthContext, store: DataStore, raw_args: dict[str, Any]) -> dict[str, Any]:
    args: EscalateToCoachArgs = _parse_args(EscalateToCoachArgs, raw_args)
    student_id = _require_non_empty(args.student_id, "student_id")
    reason = _require_non_empty(args.reason, "reason")
    summary = _require_non_empty(args.summary, "summary")

    if ctx.role == "coach":
        raise ToolError("forbidden", "Coaches cannot escalate tasks to themselves.")

    authorize_student(ctx, student_id)

    student = store.students_by_id[student_id]
    coach_id = student.get("coach_id")
    if not coach_id:
        raise ToolError("invalid_request", f"Student '{student_id}' has no assigned coach.")

    task_id = f"T-{store.task_counter + 1:04d}"
    log_entry = {
        "timestamp": store.now.isoformat(),
        "tool": "escalate_to_coach",
        "caller_id": ctx.caller_id,
        "role": ctx.role,
        "args": {"student_id": student_id, "reason": reason, "summary": summary},
        "result": {"task_id": task_id, "student_id": student_id, "coach_id": coach_id, "reason": reason},
    }

    store.append_action(log_entry)
    committed_id = store.next_task_id()

    return {
        "task": {
            "task_id": committed_id,
            "student_id": student_id,
            "coach_id": coach_id,
            "reason": reason,
        }
    }


def log_feedback(ctx: AuthContext, store: DataStore, raw_args: dict[str, Any]) -> dict[str, Any]:
    args: LogFeedbackArgs = _parse_args(LogFeedbackArgs, raw_args)
    student_id = _require_non_empty(args.student_id, "student_id")
    text = _require_non_empty(args.text, "text")
    if len(text) > MAX_FEEDBACK_LENGTH:
        raise ToolError("invalid_request", f"'text' must not exceed {MAX_FEEDBACK_LENGTH} characters.")

    authorize_student(ctx, student_id)

    feedback_id = f"FB-{store.feedback_counter + 1:04d}"
    log_entry = {
        "timestamp": store.now.isoformat(),
        "tool": "log_feedback",
        "caller_id": ctx.caller_id,
        "role": ctx.role,
        "args": {"student_id": student_id, "text": text},
        "result": {"feedback_id": feedback_id, "student_id": student_id},
    }

    store.append_action(log_entry)
    committed_id = store.next_feedback_id()

    return {
        "feedback": {
            "feedback_id": committed_id,
            "student_id": student_id,
        }
    }
