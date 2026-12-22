"""Database-backed, restart-safe order lifecycle simulator.

Uses persisted ``orders.status_updated_at`` timestamps (not in-memory timers) so
restarting the backend cleanly recovers and advances missed transitions in exact
order without skipping states or duplicating ``order_status_history`` rows.
"""

import asyncio
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import logging

from sqlalchemy.orm import Session

from backend.app.config import get_settings
from backend.app.database.session import get_session_factory
from backend.app.models.order import Order
from backend.app.services.order_lifecycle import transition_order_status

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class SimulatorTimings:
    """Accelerated demonstration timings (distinct from calculated delivery ETA)."""

    placed_to_accepted_seconds: int = 10
    accepted_to_preparing_seconds: int = 15
    preparing_to_out_seconds: int = 30
    out_to_delivered_seconds: int = 45

    def next_step(self, current_status: str) -> tuple[str, int] | None:
        if current_status == "PLACED":
            return ("ACCEPTED", self.placed_to_accepted_seconds)
        if current_status == "ACCEPTED":
            return ("PREPARING", self.accepted_to_preparing_seconds)
        if current_status == "PREPARING":
            return ("OUT_FOR_DELIVERY", self.preparing_to_out_seconds)
        if current_status == "OUT_FOR_DELIVERY":
            return ("DELIVERED", self.out_to_delivered_seconds)
        return None


def get_configured_timings() -> SimulatorTimings:
    s = get_settings()
    return SimulatorTimings(
        placed_to_accepted_seconds=s.simulator_placed_to_accepted_seconds,
        accepted_to_preparing_seconds=s.simulator_accepted_to_preparing_seconds,
        preparing_to_out_seconds=s.simulator_preparing_to_out_seconds,
        out_to_delivered_seconds=s.simulator_out_to_delivered_seconds,
    )


def _as_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def advance_order_if_due(
    db: Session,
    order_id: str,
    *,
    now: datetime | None = None,
    timings: SimulatorTimings | None = None,
) -> list[str]:
    """Advance one order through all elapsed states strictly in order.

    Returns the list of newly applied statuses (empty if not due or terminal).
    """
    cfg = timings or get_configured_timings()
    ref_now = _as_utc(now or datetime.now(timezone.utc))
    applied: list[str] = []

    for _ in range(4):
        row = (
            db.query(Order.status, Order.status_updated_at)
            .execution_options(populate_existing=True)
            .filter(Order.id == order_id)
            .first()
        )
        if row is None:
            break
        curr_status, status_updated_at = row
        step = cfg.next_step(curr_status)
        if step is None:
            break
        next_status, delay_seconds = step
        due_at = _as_utc(status_updated_at) + timedelta(seconds=delay_seconds)
        if ref_now < due_at:
            break

        moved = transition_order_status(
            db,
            order_id,
            next_status,
            note=f"Simulated lifecycle transition ({curr_status} -> {next_status}).",
            transition_time=due_at,
        )
        if not moved:
            # Another simulator instance or cancellation already updated this order.
            break
        applied.append(next_status)

    return applied


def process_due_orders(
    db: Session,
    *,
    now: datetime | None = None,
    timings: SimulatorTimings | None = None,
) -> int:
    """Process all non-terminal orders whose next simulated transition is due."""
    order_ids = [
        row[0]
        for row in (
            db.query(Order.id)
            .filter(
                Order.status.in_(
                    ("PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY")
                )
            )
            .order_by(Order.created_at.asc(), Order.id.asc())
            .all()
        )
    ]
    total_transitions = 0
    for oid in order_ids:
        total_transitions += len(
            advance_order_if_due(db, oid, now=now, timings=timings)
        )
    return total_transitions


class OrderSimulatorRunner:
    """Non-blocking background polling runner managed by FastAPI lifespan."""

    def __init__(self, poll_interval_seconds: float | None = None) -> None:
        self._poll_interval = poll_interval_seconds
        self._stop_event = asyncio.Event()
        self._task: asyncio.Task[None] | None = None

    def _poll_once(self) -> int:
        session_factory = get_session_factory()
        with session_factory() as db:
            return process_due_orders(db)

    async def _loop(self) -> None:
        interval = (
            self._poll_interval
            if self._poll_interval is not None
            else get_settings().simulator_poll_interval_seconds
        )
        while not self._stop_event.is_set():
            try:
                await asyncio.to_thread(self._poll_once)
            except Exception:
                logger.exception("Order simulator polling cycle failed.")
            try:
                await asyncio.wait_for(self._stop_event.wait(), timeout=interval)
            except asyncio.TimeoutError:
                continue

    def start(self) -> None:
        if self._task is None or self._task.done():
            self._stop_event.clear()
            self._task = asyncio.create_task(self._loop())

    async def stop(self) -> None:
        self._stop_event.set()
        if self._task is not None:
            try:
                await asyncio.wait_for(self._task, timeout=5.0)
            except asyncio.TimeoutError:
                self._task.cancel()
            self._task = None
