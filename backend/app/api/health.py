"""Health check endpoints."""

from fastapi import APIRouter

router = APIRouter(prefix="/api", tags=["health"])


@router.get("/health")
def health_check() -> dict[str, str]:
    """Liveness check endpoint (does not expose secrets or internal config)."""
    return {"status": "ok", "service": "twiggy-genie-api"}
