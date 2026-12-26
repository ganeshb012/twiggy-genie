"""Authenticated SSE streaming chat endpoint (Phase 4D1)."""

import asyncio
from contextlib import suppress

from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from backend.app.agents.order_agent import run_order_agent_turn
from backend.app.agents.streaming import get_turn_coordinator, request_id_exists_in_db
from backend.app.auth.dependencies import get_current_user
from backend.app.database.session import get_db, get_session_factory
from backend.app.models.user import User
from backend.app.schemas.chat import ChatStreamRequest, format_sse_event
from backend.app.services.conversation import (
    ConversationNotFoundError,
    get_owned_conversation,
)

router = APIRouter(prefix="/api/chat", tags=["chat"])


def _extract_bearer_token(request: Request) -> str:
    auth = request.headers.get("Authorization") or ""
    parts = auth.split(" ", 1)
    if len(parts) == 2 and parts[0].lower() == "bearer" and parts[1].strip():
        return parts[1].strip()
    raise HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Missing bearer token.",
    )


@router.post("/stream")
async def chat_stream_endpoint(
    payload: ChatStreamRequest,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> StreamingResponse:
    """Stream real-time LLM deltas, MCP tool events, cart updates, and confirmation gates."""
    bearer_token = _extract_bearer_token(request)

    try:
        get_owned_conversation(db, current_user.id, payload.conversation_id)
    except ConversationNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc

    coordinator = get_turn_coordinator()
    acquired, err_code = await coordinator.try_acquire(
        current_user.id,
        payload.conversation_id,
        payload.client_request_id,
    )
    if not acquired:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=err_code or "CONCURRENT_TURN_IN_PROGRESS",
        )

    if request_id_exists_in_db(db, payload.conversation_id, payload.client_request_id):
        await coordinator.release(current_user.id, payload.conversation_id)
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="DUPLICATE_REQUEST",
        )

    app_state = request.app.state
    custom_mcp_client = getattr(app_state, "chat_mcp_client", None)
    custom_llm = getattr(app_state, "chat_llm", None)
    custom_store = getattr(app_state, "chat_confirmation_store", None)
    custom_db_factory = getattr(app_state, "chat_db_factory", None) or get_session_factory()

    async def _event_generator():
        queue: asyncio.Queue[tuple[str, dict] | None] = asyncio.Queue()

        async def _on_event(event_type: str, data: dict) -> None:
            await queue.put((event_type, data))

        async def _run_turn() -> None:
            try:
                await queue.put(
                    (
                        "turn_started",
                        {
                            "conversation_id": payload.conversation_id,
                            "client_request_id": payload.client_request_id,
                        },
                    )
                )
                result = await run_order_agent_turn(
                    payload.message,
                    user_id=current_user.id,
                    conversation_id=payload.conversation_id,
                    bearer_token=bearer_token,
                    confirmation_store=custom_store,
                    mcp_client=custom_mcp_client,
                    llm=custom_llm,
                    db_session_factory=custom_db_factory,
                    persist_conversation=True,
                    client_request_id=payload.client_request_id,
                    on_event=_on_event,
                )
                if result.status == "error":
                    await queue.put(
                        (
                            "error",
                            {
                                "error_code": result.error or "AGENT_ERROR",
                                "message": result.response_text,
                            },
                        )
                    )
                await queue.put(
                    (
                        "done",
                        {
                            "status": result.status,
                            "awaiting_confirmation": result.awaiting_confirmation,
                            "confirmation_stage": result.confirmation_stage,
                            "order_id": (result.order or {}).get("order_id"),
                            **({"token_usage": result.token_usage} if result.token_usage else {}),
                        },
                    )
                )
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                await queue.put(
                    (
                        "error",
                        {
                            "error_code": "STREAM_ERROR",
                            "message": f"Chat stream interrupted ({type(exc).__name__}).",
                        },
                    )
                )
                await queue.put(("done", {"status": "error"}))
            finally:
                await coordinator.release(current_user.id, payload.conversation_id)
                await queue.put(None)

        task = asyncio.create_task(_run_turn())
        try:
            while True:
                if await request.is_disconnected():
                    task.cancel()
                    with suppress(asyncio.CancelledError):
                        await task
                    break
                item = await queue.get()
                if item is None:
                    break
                ev_type, ev_data = item
                yield format_sse_event(ev_type, ev_data)
        finally:
            if not task.done():
                task.cancel()
                with suppress(asyncio.CancelledError):
                    await task

    return StreamingResponse(
        _event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )
