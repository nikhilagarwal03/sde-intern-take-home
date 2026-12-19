"""FastAPI application entry point for the Alcovia AI Assistant Tool Layer."""

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from app.auth import build_auth_context
from app.errors import ToolError, error_response_payload
from app.schemas import TOOL_DEFINITIONS, ToolRequest
from app.store import DataStore
from app.tools import TOOL_REGISTRY


def create_app(store: DataStore | None = None) -> FastAPI:
    """Create and configure the FastAPI application."""
    app = FastAPI(title="Alcovia AI Assistant Tool Layer", version="0.1.0")
    app.state.store = store if store is not None else DataStore()

    @app.exception_handler(ToolError)
    async def handle_tool_error(_request: Request, exc: ToolError) -> JSONResponse:
        return JSONResponse(
            status_code=200,
            content=error_response_payload(exc.code, exc.message),
        )

    @app.exception_handler(RequestValidationError)
    async def handle_validation_error(_request: Request, exc: RequestValidationError) -> JSONResponse:
        return JSONResponse(
            status_code=200,
            content=error_response_payload("invalid_request", f"Invalid request: {exc.errors()}"),
        )

    @app.get("/tools")
    async def list_tools() -> dict:
        return {"tools": TOOL_DEFINITIONS}

    @app.post("/tools/{tool_name}")
    async def call_tool(tool_name: str, payload: ToolRequest) -> dict:
        handler = TOOL_REGISTRY.get(tool_name)
        if handler is None:
            raise ToolError(
                "not_found",
                f"Tool '{tool_name}' does not exist.",
            )
        ctx = build_auth_context(app.state.store, payload.caller_id, payload.role)
        data = handler(ctx, app.state.store, payload.args)
        return {"ok": True, "data": data}

    @app.post("/reset")
    async def reset_state() -> dict:
        app.state.store.reset()
        return {"ok": True, "data": {"reset": True}}

    return app


app = create_app()
