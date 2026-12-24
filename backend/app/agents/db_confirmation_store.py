"""Database-backed durable confirmation store for Phase 4C1.

Replaces the temporary in-memory ``PendingConfirmationStore`` with PostgreSQL
persistence (and SQLite compatibility for isolated tests):
- Encrypts recoverable ``confirmation_id`` tokens at rest via Fernet using a
  separate server-side secret (``CONFIRMATION_ENCRYPTION_KEY``).
- Never persists plaintext tokens or JWTs.
- Performs atomic conditional ``UPDATE`` for ``pending`` -> ``in_flight`` claims
  so concurrent approval requests cannot place duplicate orders.
- Marks interrupted/timed-out ``in_flight`` rows as ``uncertain`` on restart
  recovery and never automatically retries them.
"""

from collections.abc import Callable
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Any

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from backend.app.agents.confirmation import PendingConfirmation, _parse_iso_utc
from backend.app.agents.crypto import (
    decrypt_confirmation_token,
    encrypt_confirmation_token,
    hash_confirmation_token,
)
from backend.app.models.conversation import PendingAgentConfirmation

_ALLOWED_STAGES = frozenset({"initial", "budget_approval", "high_value"})


def _normalize_stage(stage: str | None) -> str:
    raw = (stage or "initial").strip().lower()
    if raw in _ALLOWED_STAGES:
        return raw
    if "budget" in raw:
        return "budget_approval"
    if "high" in raw or "additional" in raw:
        return "high_value"
    return "initial"


def _sanitize_summary(obj: Any) -> Any:
    """Strip any secret or token fields before persisting preview metadata."""
    blocked = {
        "confirmation_id",
        "encrypted_token",
        "token_hash",
        "authorization",
        "bearer_token",
        "access_token",
        "jwt",
        "api_key",
        "password",
    }
    if isinstance(obj, dict):
        return {
            str(k): _sanitize_summary(v)
            for k, v in obj.items()
            if str(k).lower() not in blocked
        }
    if isinstance(obj, list):
        return [_sanitize_summary(v) for v in obj]
    return obj


def _to_decimal_or_none(value: Any) -> Decimal | None:
    if value is None or value == "":
        return None
    try:
        return Decimal(str(value)).quantize(Decimal("0.01"))
    except Exception:
        return None


class DatabasePendingConfirmationStore:
    """Durable SQLAlchemy-backed confirmation store with Fernet encryption at rest."""

    def __init__(
        self,
        session_factory: Callable[[], Session],
        encryption_key: str,
        *,
        jwt_secret: str = "",
        in_flight_timeout_seconds: int = 60,
    ) -> None:
        self._session_factory = session_factory
        self._encryption_key = encryption_key
        self._jwt_secret = jwt_secret
        self._in_flight_timeout_seconds = max(5, in_flight_timeout_seconds)

    def _row_to_pending(self, row: PendingAgentConfirmation) -> PendingConfirmation:
        token = decrypt_confirmation_token(
            row.encrypted_token,
            self._encryption_key,
            jwt_secret=self._jwt_secret,
        )
        return PendingConfirmation(
            user_id=row.user_id,
            conversation_id=row.conversation_id,
            confirmation_id=token,
            stage=row.stage,
            cart_id=row.cart_id,
            cart_version=row.cart_version,
            total=f"{row.total:.2f}" if row.total is not None else "0.00",
            expires_at=_parse_iso_utc(row.expires_at),
            requires_budget_approval=bool(row.requires_budget_approval),
            requires_additional_confirmation=bool(row.requires_additional_confirmation),
            preview_summary=dict(row.preview_summary or {}),
        )

    def _set_sync(self, pending: PendingConfirmation) -> None:
        now = datetime.now(timezone.utc)
        encrypted = encrypt_confirmation_token(
            pending.confirmation_id,
            self._encryption_key,
            jwt_secret=self._jwt_secret,
        )
        token_hash = hash_confirmation_token(pending.confirmation_id)
        stage = _normalize_stage(pending.stage)
        total_dec = _to_decimal_or_none(pending.total)
        safe_summary = _sanitize_summary(pending.preview_summary or {})
        expires_at = _parse_iso_utc(pending.expires_at)

        with self._session_factory() as db:
            existing = db.scalar(
                select(PendingAgentConfirmation).where(
                    PendingAgentConfirmation.conversation_id == pending.conversation_id
                )
            )
            if existing is not None:
                if existing.user_id != pending.user_id:
                    raise PermissionError("Conversation confirmation belongs to a different user.")
                existing.encrypted_token = encrypted
                existing.token_hash = token_hash
                existing.stage = stage
                existing.status = "pending"
                existing.cart_id = pending.cart_id
                existing.cart_version = pending.cart_version
                existing.total = total_dec
                existing.requires_budget_approval = bool(pending.requires_budget_approval)
                existing.requires_additional_confirmation = bool(
                    pending.requires_additional_confirmation
                )
                existing.preview_summary = safe_summary
                existing.expires_at = expires_at
                existing.claimed_at = None
                existing.resolved_order_id = None
                existing.updated_at = now
            else:
                db.add(
                    PendingAgentConfirmation(
                        user_id=pending.user_id,
                        conversation_id=pending.conversation_id,
                        encrypted_token=encrypted,
                        token_hash=token_hash,
                        stage=stage,
                        status="pending",
                        cart_id=pending.cart_id,
                        cart_version=pending.cart_version,
                        total=total_dec,
                        requires_budget_approval=bool(pending.requires_budget_approval),
                        requires_additional_confirmation=bool(
                            pending.requires_additional_confirmation
                        ),
                        preview_summary=safe_summary,
                        expires_at=expires_at,
                        created_at=now,
                        updated_at=now,
                    )
                )
            db.commit()

    def _get_sync(self, user_id: str, conversation_id: str) -> PendingConfirmation | None:
        with self._session_factory() as db:
            row = db.scalar(
                select(PendingAgentConfirmation).where(
                    PendingAgentConfirmation.conversation_id == conversation_id,
                    PendingAgentConfirmation.user_id == user_id,
                    PendingAgentConfirmation.status == "pending",
                )
            )
            if row is None:
                return None
            return self._row_to_pending(row)

    def _get_status_sync(self, user_id: str, conversation_id: str) -> str | None:
        with self._session_factory() as db:
            return db.scalar(
                select(PendingAgentConfirmation.status).where(
                    PendingAgentConfirmation.conversation_id == conversation_id,
                    PendingAgentConfirmation.user_id == user_id,
                )
            )

    def _clear_sync(
        self,
        user_id: str,
        conversation_id: str,
        *,
        status: str = "cancelled",
    ) -> None:
        now = datetime.now(timezone.utc)
        with self._session_factory() as db:
            db.execute(
                update(PendingAgentConfirmation)
                .where(
                    PendingAgentConfirmation.conversation_id == conversation_id,
                    PendingAgentConfirmation.user_id == user_id,
                    PendingAgentConfirmation.status == "pending",
                )
                .values(status=status, updated_at=now)
            )
            db.commit()

    def _claim_sync(
        self,
        user_id: str,
        conversation_id: str,
        *,
        now: datetime | None = None,
    ) -> tuple[PendingConfirmation | None, str | None]:
        ref_now = now or datetime.now(timezone.utc)
        with self._session_factory() as db:
            # Atomic conditional UPDATE guarantees only one concurrent caller can claim.
            result = db.execute(
                update(PendingAgentConfirmation)
                .where(
                    PendingAgentConfirmation.conversation_id == conversation_id,
                    PendingAgentConfirmation.user_id == user_id,
                    PendingAgentConfirmation.status == "pending",
                    PendingAgentConfirmation.expires_at > ref_now,
                )
                .values(status="in_flight", claimed_at=ref_now, updated_at=ref_now)
            )
            if result.rowcount == 1:
                row = db.scalar(
                    select(PendingAgentConfirmation).where(
                        PendingAgentConfirmation.conversation_id == conversation_id,
                        PendingAgentConfirmation.user_id == user_id,
                    )
                )
                db.commit()
                if row is None:
                    return None, "missing"
                return self._row_to_pending(row), None

            # Not claimed — inspect current state to return accurate reason.
            existing = db.scalar(
                select(PendingAgentConfirmation).where(
                    PendingAgentConfirmation.conversation_id == conversation_id,
                    PendingAgentConfirmation.user_id == user_id,
                )
            )
            if existing is None:
                return None, "missing"
            if existing.status == "in_flight":
                return None, "in_flight"
            if existing.status == "uncertain":
                return None, "uncertain"
            if existing.status == "pending" and _parse_iso_utc(existing.expires_at) <= ref_now:
                existing.status = "expired"
                existing.updated_at = ref_now
                db.commit()
                return None, "expired"
            return None, existing.status

    def _mark_consumed_sync(
        self,
        user_id: str,
        conversation_id: str,
        order_id: str | None = None,
    ) -> None:
        now = datetime.now(timezone.utc)
        with self._session_factory() as db:
            db.execute(
                update(PendingAgentConfirmation)
                .where(
                    PendingAgentConfirmation.conversation_id == conversation_id,
                    PendingAgentConfirmation.user_id == user_id,
                    PendingAgentConfirmation.status == "in_flight",
                )
                .values(
                    status="consumed",
                    resolved_order_id=order_id,
                    updated_at=now,
                )
            )
            db.commit()

    def _mark_uncertain_sync(self, user_id: str, conversation_id: str) -> None:
        now = datetime.now(timezone.utc)
        with self._session_factory() as db:
            db.execute(
                update(PendingAgentConfirmation)
                .where(
                    PendingAgentConfirmation.conversation_id == conversation_id,
                    PendingAgentConfirmation.user_id == user_id,
                    PendingAgentConfirmation.status == "in_flight",
                )
                .values(status="uncertain", updated_at=now)
            )
            db.commit()

    def _mark_cancelled_from_in_flight_sync(self, user_id: str, conversation_id: str) -> None:
        now = datetime.now(timezone.utc)
        with self._session_factory() as db:
            db.execute(
                update(PendingAgentConfirmation)
                .where(
                    PendingAgentConfirmation.conversation_id == conversation_id,
                    PendingAgentConfirmation.user_id == user_id,
                    PendingAgentConfirmation.status == "in_flight",
                )
                .values(status="cancelled", updated_at=now)
            )
            db.commit()

    def _reconcile_interrupted_sync(self, *, now: datetime | None = None) -> int:
        """Mark stale ``in_flight`` confirmations as ``uncertain`` after restart/timeout."""
        ref_now = now or datetime.now(timezone.utc)
        cutoff = ref_now - timedelta(seconds=self._in_flight_timeout_seconds)
        with self._session_factory() as db:
            result = db.execute(
                update(PendingAgentConfirmation)
                .where(
                    PendingAgentConfirmation.status == "in_flight",
                    PendingAgentConfirmation.claimed_at <= cutoff,
                )
                .values(status="uncertain", updated_at=ref_now)
            )
            db.commit()
            return int(result.rowcount or 0)

    # ---- Async-compatible interface matching PendingConfirmationStore ----

    async def set(self, pending: PendingConfirmation) -> None:
        self._set_sync(pending)

    async def get(self, user_id: str, conversation_id: str) -> PendingConfirmation | None:
        return self._get_sync(user_id, conversation_id)

    async def get_status(self, user_id: str, conversation_id: str) -> str | None:
        return self._get_status_sync(user_id, conversation_id)

    async def clear(self, user_id: str, conversation_id: str) -> None:
        self._clear_sync(user_id, conversation_id)

    async def is_in_flight(self, user_id: str, conversation_id: str) -> bool:
        return self._get_status_sync(user_id, conversation_id) == "in_flight"

    async def is_uncertain(self, user_id: str, conversation_id: str) -> bool:
        return self._get_status_sync(user_id, conversation_id) == "uncertain"

    async def release_in_flight(self, user_id: str, conversation_id: str) -> None:
        # No-op for DB store; explicit transitions use mark_consumed / mark_uncertain /
        # mark_cancelled_from_in_flight so interrupted rows never vanish silently.
        return None

    async def claim(
        self,
        user_id: str,
        conversation_id: str,
        *,
        now: datetime | None = None,
    ) -> tuple[PendingConfirmation | None, str | None]:
        return self._claim_sync(user_id, conversation_id, now=now)

    async def mark_consumed(
        self,
        user_id: str,
        conversation_id: str,
        order_id: str | None = None,
    ) -> None:
        self._mark_consumed_sync(user_id, conversation_id, order_id=order_id)

    async def mark_uncertain(self, user_id: str, conversation_id: str) -> None:
        self._mark_uncertain_sync(user_id, conversation_id)

    async def mark_cancelled_from_in_flight(self, user_id: str, conversation_id: str) -> None:
        self._mark_cancelled_from_in_flight_sync(user_id, conversation_id)

    async def reconcile_interrupted(self, *, now: datetime | None = None) -> int:
        return self._reconcile_interrupted_sync(now=now)


def build_default_confirmation_store() -> DatabasePendingConfirmationStore:
    """Build the production runtime confirmation store backed by configured DB."""
    from backend.app.config import get_settings
    from backend.app.database.session import get_session_factory

    settings = get_settings()
    return DatabasePendingConfirmationStore(
        get_session_factory(),
        settings.confirmation_encryption_key,
        jwt_secret=settings.jwt_secret_key,
        in_flight_timeout_seconds=settings.confirmation_in_flight_timeout_seconds,
    )
