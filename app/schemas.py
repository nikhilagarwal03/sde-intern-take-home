"""Request/response envelopes and model-facing tool schemas."""

from typing import Any, Literal, Optional
from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.errors import ErrorCode

RoleType = Literal["teen", "parent", "coach"]


class ToolRequest(BaseModel):
    """Standard request envelope for POST /tools/{tool_name}."""

    caller_id: str = Field(..., description="Authenticated caller ID from the app.")
    role: RoleType = Field(..., description="Authenticated caller role: teen, parent, or coach.")
    args: dict[str, Any] = Field(default_factory=dict, description="Tool-specific arguments.")

    @field_validator("caller_id")
    @classmethod
    def caller_id_must_not_be_blank(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("caller_id must not be empty")
        return stripped


class ErrorDetail(BaseModel):
    """Error payload inside ErrorResponse."""

    code: ErrorCode
    message: str


class ErrorResponse(BaseModel):
    """Standard error envelope."""

    ok: Literal[False] = False
    error: ErrorDetail


class SuccessResponse(BaseModel):
    """Standard success envelope."""

    ok: Literal[True] = True
    data: dict[str, Any]


# --- Argument schemas for GET /tools ---

class ListStudentsArgs(BaseModel):
    name: Optional[str] = Field(
        default=None,
        description="Optional partial student name filter (case-insensitive).",
    )


class GetRoadmapArgs(BaseModel):
    student_id: str = Field(..., description="Target student ID (e.g., ST001).")


class ListSessionsArgs(BaseModel):
    student_id: str = Field(..., description="Target student ID (e.g., ST001).")
    status: Optional[Literal["upcoming", "past"]] = Field(
        default=None,
        description="Optional filter: 'upcoming', 'past', or omitted for all sessions.",
    )


class GetProgressArgs(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    student_id: str = Field(..., description="Target student ID (e.g., ST012).")
    from_date: Optional[str] = Field(
        default=None,
        alias="from",
        description="Optional inclusive start date (YYYY-MM-DD).",
    )
    to_date: Optional[str] = Field(
        default=None,
        alias="to",
        description="Optional inclusive end date (YYYY-MM-DD).",
    )


class SearchFaqsArgs(BaseModel):
    query: str = Field(..., description="Natural-language question or keywords to search.")


class RescheduleSessionArgs(BaseModel):
    session_id: str = Field(..., description="Target session ID (e.g., S005).")
    new_datetime: str = Field(
        ...,
        description="New ISO-8601 datetime with explicit timezone offset (e.g., 2026-12-28T17:30:00+05:30).",
    )


class EscalateToCoachArgs(BaseModel):
    student_id: str = Field(..., description="Target student ID (e.g., ST009).")
    reason: str = Field(..., description="Short reason code or label (e.g., mentor_change).")
    summary: str = Field(..., description="Clear summary of the issue and context for the coach.")


class LogFeedbackArgs(BaseModel):
    student_id: str = Field(..., description="Target student ID (e.g., ST010).")
    text: str = Field(..., description="Feedback or complaint text.")


TOOL_DEFINITIONS: list[dict[str, Any]] = [
    {
        "name": "list_students",
        "description": (
            "List all students the caller is authorized to access. Call this first when a parent "
            "or coach refers to a student by name or when you need a valid student_id. Optional "
            "name filters authorized students by case-insensitive partial match. Returns an empty "
            "list if none match; never exposes unrelated students."
        ),
        "parameters": ListStudentsArgs.model_json_schema(by_alias=True),
    },
    {
        "name": "get_roadmap",
        "description": (
            "Get a student's goals and milestones with completion statuses and due dates. Call when "
            "asked about roadmap progress or remaining milestones. Requires student_id. Returns "
            "not_found if an authorized student has no roadmap yet, or forbidden if the caller "
            "cannot access that student."
        ),
        "parameters": GetRoadmapArgs.model_json_schema(by_alias=True),
    },
    {
        "name": "list_sessions",
        "description": (
            "List mentor 1-on-1 sessions for a student, sorted earliest first. Call when asked about "
            "past, next, or all sessions, or to find a session_id before rescheduling. Requires "
            "student_id. Optional status accepts 'upcoming', 'past', or can be omitted for all "
            "sessions. Internal mentor notes are never returned."
        ),
        "parameters": ListSessionsArgs.model_json_schema(by_alias=True),
    },
    {
        "name": "get_progress",
        "description": (
            "Get dated coach progress notes for a student, sorted earliest first. Call when asked "
            "how a student is doing over time. Requires student_id. Optional from and to "
            "(YYYY-MM-DD) filter dates inclusively. Returns invalid_request if from is after to "
            "or dates are malformed."
        ),
        "parameters": GetProgressArgs.model_json_schema(by_alias=True),
    },
    {
        "name": "search_faqs",
        "description": (
            "Search Alcovia program FAQs by natural-language query. Call when asked general policy "
            "or program questions (session length, workshops, refunds, pauses). Do not use this to "
            "check a student's personal data. Returns most relevant and up-to-date entries; "
            "restricted internal entries are hidden from teens and parents."
        ),
        "parameters": SearchFaqsArgs.model_json_schema(by_alias=True),
    },
    {
        "name": "reschedule_session",
        "description": (
            "Move an upcoming scheduled session to a new date and time. Call only when the user "
            "clearly asks to move a specific session and provides a target time. Requires session_id "
            "(obtain via list_sessions first if unknown) and new_datetime (ISO-8601 with timezone, "
            "e.g. 2026-12-28T17:30:00+05:30). Cannot move past, completed, or cancelled sessions; "
            "returns needs_clarification if a session lookup is ambiguous."
        ),
        "parameters": RescheduleSessionArgs.model_json_schema(by_alias=True),
    },
    {
        "name": "escalate_to_coach",
        "description": (
            "Create a follow-up task for a student's assigned coach. Call when a teen or parent "
            "requests a coach action you cannot perform directly (such as changing mentors, pausing "
            "the program, or resolving scheduling conflicts). Requires student_id, short reason, "
            "and summary. Records the task without sending live messages."
        ),
        "parameters": EscalateToCoachArgs.model_json_schema(by_alias=True),
    },
    {
        "name": "log_feedback",
        "description": (
            "Record feedback or a complaint for a student. Call when a caller shares praise, "
            "concerns, or complaints about a session, workshop, or program experience. Requires "
            "student_id and non-empty text. Records the feedback without sending external "
            "notifications."
        ),
        "parameters": LogFeedbackArgs.model_json_schema(by_alias=True),
    },
]
