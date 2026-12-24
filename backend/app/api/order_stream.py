"""Authenticated SSE real-time order tracking endpoint (Phase 4D2)."""

import asyncio
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.responses import StreamingResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.auth.dependencies import get_current_user
from backend.app.config import get_settings
from backend.app.database.session import get_db, get_session_factory
from backend.app.models.order import Order, OrderStatusHistory
from backend.app.models.user import User
from backend.app.schemas.order_stream import (
    format_order_sse_event,
    make_history_event_id,
    parse_last_event_id,
)
from backend.app.services.order_lifecycle import CANCELLABLE_STATUSES, TERMINAL_STATUSES

router = APIRouter(prefix="/api/orders", tags=["orders"])


def _utcnow_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _order_payload(order: Order) -> dict:
    return {
        "order_id": order.id,
        "status": order.status,
        "status_updated_at": order.status_updated_at.isoformat() if order.status_updated_at else None,
        "estimated_eta_minutes": order.estimated_eta_minutes,
        "can_cancel": order.status in CANCELLABLE_STATUSES,
        "cancelled_at": order.cancelled_at.isoformat() if order.cancelled_at else None,
        "cancellation_reason": order.cancellation_reason,
    }


def _history_payload(order: Order, entry: OrderStatusHistory) -> dict:
    return {
        "order_id": order.id,
        "history_id": entry.id,
        "from_status": entry.from_status,
        "status": entry.to_status,
        "note": entry.note,
        "timestamp": entry.created_at.isoformat() if entry.created_at else None,
        "estimated_eta_minutes": order.estimated_eta_minutes,
        "can_cancel": order.status in CANCELLABLE_STATUSES,
    }


@router.get("/{order_id}/stream")
async def stream_order_tracking(
    order_id: str,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> StreamingResponse:
    """Stream persisted order lifecycle transitions over SSE (read-only, owner-only)."""
    # Reject query-string tokens (never expose credentials in URLs).
    if "token" in request.query_params or "access_token" in request.query_params:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Authentication tokens must be passed via Authorization header, not URL query parameters.",
        )

    # Verify existence & ownership BEFORE opening the SSE stream.
    order = db.scalar(
        select(Order).where(Order.id == order_id, Order.user_id == current_user.id)
    )
    if order is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Order not found.",
        )

    last_history_id = parse_last_event_id(order_id, request.headers.get("Last-Event-ID"))
    settings = get_settings()
    session_factory = (
        getattr(request.app.state, "order_stream_db_factory", None) or get_session_factory()
    )
    poll_interval = float(
        getattr(
            request.app.state,
            "order_stream_poll_seconds",
            max(0.5, min(settings.simulator_poll_interval_seconds, 5.0)),
        )
    )
    heartbeat_interval = float(
        getattr(request.app.state, "order_stream_heartbeat_seconds", 15.0)
    )
    max_duration_seconds = float(
        getattr(request.app.state, "order_stream_max_seconds", 300.0)
    )

    async def _event_generator():
        seen_ids: set[str] = set()
        started_at = asyncio.get_running_loop().time()
        last_heartbeat = started_at

        # Short-lived read helper so DB connections are ALWAYS released between polls.
        def _read_state():
            with session_factory() as s:
                cur_order = s.scalar(
                    select(Order).where(
                        Order.id == order_id, Order.user_id == current_user.id
                    )
                )
                if cur_order is None:
                    return None, []
                hist = list(
                    s.scalars(
                        select(OrderStatusHistory)
                        .where(OrderStatusHistory.order_id == order_id)
                        .order_by(OrderStatusHistory.created_at.asc(), OrderStatusHistory.id.asc())
                    ).all()
                )
                return cur_order, hist

        try:
            cur_order, hist = _read_state()
            if cur_order is None:
                yield format_order_sse_event(
                    "stream_error",
                    {"order_id": order_id, "error_code": "ORDER_NOT_FOUND", "message": "Order not found."},
                )
                return

            # If reconnecting with a valid order-scoped Last-Event-ID, skip events up to and including it.
            resume_after_found = False
            if last_history_id is not None:
                for h in hist:
                    seen_ids.add(h.id)
                    if h.id == last_history_id:
                        resume_after_found = True
                        break
                if not resume_after_found:
                    # Unknown or stale Last-Event-ID: reset safely to full snapshot without crashing.
                    seen_ids.clear()

            # Emit initial order snapshot (fresh connect or unrecoverable Last-Event-ID).
            if not resume_after_found:
                latest_ev_id = (
                    make_history_event_id(order_id, hist[-1].id) if hist else None
                )
                snapshot = _order_payload(cur_order)
                snapshot["history_count"] = len(hist)
                yield format_order_sse_event("order_snapshot", snapshot, event_id=latest_ev_id)
                for h in hist:
                    seen_ids.add(h.id)

            # Emit any transitions that occurred after Last-Event-ID (on reconnect).
            if resume_after_found:
                for h in hist:
                    if h.id in seen_ids:
                        continue
                    seen_ids.add(h.id)
                    ev_id = make_history_event_id(order_id, h.id)
                    yield format_order_sse_event(
                        "order_status_changed",
                        _history_payload(cur_order, h),
                        event_id=ev_id,
                    )

            # Close immediately if already in terminal state.
            if cur_order.status in TERMINAL_STATUSES:
                term_ev = "order_delivered" if cur_order.status == "DELIVERED" else "order_cancelled"
                yield format_order_sse_event(term_ev, _order_payload(cur_order))
                yield format_order_sse_event(
                    "stream_completed",
                    {"order_id": order_id, "final_status": cur_order.status, "timestamp": _utcnow_iso()},
                )
                return

            # Poll cleanly with released DB connections between intervals.
            while True:
                if await request.is_disconnected():
                    break
                now_mono = asyncio.get_running_loop().time()
                if now_mono - started_at >= max_duration_seconds:
                    yield format_order_sse_event(
                        "stream_completed",
                        {"order_id": order_id, "reason": "max_duration_reached", "timestamp": _utcnow_iso()},
                    )
                    break

                await asyncio.sleep(poll_interval)
                if await request.is_disconnected():
                    break

                cur_order, hist = _read_state()
                if cur_order is None:
                    yield format_order_sse_event(
                        "stream_error",
                        {"order_id": order_id, "error_code": "ORDER_NOT_FOUND", "message": "Order no longer exists."},
                    )
                    break

                emitted_any = False
                for h in hist:
                    if h.id in seen_ids:
                        continue
                    seen_ids.add(h.id)
                    emitted_any = True
                    ev_id = make_history_event_id(order_id, h.id)
                    yield format_order_sse_event(
                        "order_status_changed",
                        _history_payload(cur_order, h),
                        event_id=ev_id,
                    )

                if cur_order.status in TERMINAL_STATUSES:
                    term_ev = "order_delivered" if cur_order.status == "DELIVERED" else "order_cancelled"
                    yield format_order_sse_event(term_ev, _order_payload(cur_order))
                    yield format_order_sse_event(
                        "stream_completed",
                        {"order_id": order_id, "final_status": cur_order.status, "timestamp": _utcnow_iso()},
                    )
                    break

                if not emitted_any and (asyncio.get_running_loop().time() - last_heartbeat) >= heartbeat_interval:
                    last_heartbeat = asyncio.get_running_loop().time()
                    yield format_order_sse_event(
                        "heartbeat",
                        {"order_id": order_id, "timestamp": _utcnow_iso()},
                    )
        except asyncio.CancelledError:
            return
        except Exception as exc:
            yield format_order_sse_event(
                "stream_error",
                {
                    "order_id": order_id,
                    "error_code": "STREAM_ERROR",
                    "message": f"Order stream interrupted ({type(exc).__name__}).",
                },
            )

    return StreamingResponse(
        _event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )
