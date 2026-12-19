"""Centralized error types and standardized error response formatting."""

from typing import Literal

ErrorCode = Literal["forbidden", "not_found", "invalid_request", "needs_clarification"]


class ToolError(Exception):
    """Domain error mapped to one of the four permitted API error codes."""

    def __init__(self, code: ErrorCode, message: str) -> None:
        self.code: ErrorCode = code
        self.message = message
        super().__init__(message)


def error_response_payload(code: ErrorCode, message: str) -> dict:
    """Build the standard error envelope required by the assignment."""
    return {
        "ok": False,
        "error": {
            "code": code,
            "message": message,
        },
    }
