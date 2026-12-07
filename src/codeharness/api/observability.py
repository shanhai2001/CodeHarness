"""Read-only observability status for the CodeHarness Web UI."""
from fastapi import APIRouter

from codeharness.observability.lifecycle import ObservabilityStatus, get_status


def make_observability_router() -> APIRouter:
    router = APIRouter(prefix="/api/observability", tags=["observability"])

    @router.get("/status", response_model=ObservabilityStatus)
    async def status() -> ObservabilityStatus:
        return get_status()

    return router
