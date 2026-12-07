"""Read-only observability API for the CodeHarness Web UI."""
from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable
from functools import lru_cache
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response

from codeharness.infrastructure.config import ObservabilityConfig
from codeharness.observability.dto import (
    OverviewSummary,
    TraceCleanupResult,
    TraceDetail,
    TracePage,
)
from codeharness.observability.lifecycle import (
    ObservabilityStatus,
    get_status,
    get_tracking_uri,
    is_loopback_address,
)
from codeharness.observability.query_service import (
    ObservabilityQueryError,
    ObservabilityQueryService,
    TraceNotFound,
)

log = logging.getLogger(__name__)
_QUERY_TIMEOUT_SECONDS = 5.0


def require_loopback(request: Request) -> None:
    """Monitoring data is local-only until an authenticated proxy exists."""
    client = request.client
    if client is None or not is_loopback_address(client.host):
        raise HTTPException(status_code=403, detail="监控仅允许本机访问")


def no_store(response: Response) -> None:
    """Monitoring data must not be cached by browsers or intermediaries."""
    response.headers["Cache-Control"] = "no-store"


@lru_cache(maxsize=4)
def _query_service(
    tracking_uri: str,
    experiment_name: str,
) -> ObservabilityQueryService:
    return ObservabilityQueryService(tracking_uri, experiment_name)


def _current_service(
    data_dir_provider: Callable[[], Path],
    config_provider: Callable[[], ObservabilityConfig],
) -> ObservabilityQueryService:
    tracking_uri = get_tracking_uri(data_dir_provider())
    if tracking_uri is None:
        raise HTTPException(status_code=503, detail="监控尚未就绪")
    return _query_service(tracking_uri, config_provider().experiment_name)


async def _run_query(
    call: Callable[[], object],
    timeout_seconds: float = _QUERY_TIMEOUT_SECONDS,
):
    try:
        return await asyncio.wait_for(
            asyncio.to_thread(call),
            timeout=timeout_seconds,
        )
    except TimeoutError as error:
        raise HTTPException(status_code=503, detail="监控查询超时，请稍后重试") from error
    except TraceNotFound as error:
        raise HTTPException(status_code=404, detail="未找到执行记录") from error
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error
    except ObservabilityQueryError as error:
        log.warning("Observability query failed (%s)", type(error).__name__)
        raise HTTPException(status_code=503, detail="监控数据暂时不可用") from error
    except HTTPException:
        raise
    except Exception as error:
        log.warning("Unexpected observability query failure (%s)", type(error).__name__)
        raise HTTPException(status_code=503, detail="监控数据暂时不可用") from error


def make_observability_router(
    data_dir_provider: Callable[[], Path],
    config_provider: Callable[[], ObservabilityConfig],
) -> APIRouter:
    router = APIRouter(
        prefix="/api/observability",
        tags=["observability"],
        dependencies=[Depends(require_loopback), Depends(no_store)],
    )

    @router.get("/status", response_model=ObservabilityStatus)
    async def status() -> ObservabilityStatus:
        return get_status()

    @router.get("/summary", response_model=OverviewSummary)
    async def summary(
        range_name: str = Query(default="24h", alias="range"),
        workspace_id: str | None = None,
    ) -> OverviewSummary:
        service = _current_service(data_dir_provider, config_provider)
        result = await _run_query(
            lambda: service.get_summary(
                range_name=range_name,
                workspace_id=workspace_id,
            )
        )
        return result  # type: ignore[return-value]

    @router.get("/traces", response_model=TracePage)
    async def traces(
        range_name: str = Query(default="24h", alias="range"),
        start_ms: int | None = Query(default=None, ge=0),
        end_ms: int | None = Query(default=None, ge=0),
        limit: int = Query(default=50, ge=1, le=100),
        cursor: str | None = None,
        status: str | None = None,
        outcome: str | None = None,
        session_id: str | None = None,
        run_id: str | None = None,
        workspace_id: str | None = None,
        model: str | None = None,
    ) -> TracePage:
        service = _current_service(data_dir_provider, config_provider)
        result = await _run_query(
            lambda: service.list_traces(
                range_name=range_name,
                start_ms=start_ms,
                end_ms=end_ms,
                limit=limit,
                cursor=cursor,
                status=status,
                outcome=outcome,
                session_id=session_id,
                run_id=run_id,
                workspace_id=workspace_id,
                model=model,
            )
        )
        return result  # type: ignore[return-value]

    @router.get("/traces/{trace_id}", response_model=TraceDetail)
    async def trace_detail(trace_id: str) -> TraceDetail:
        service = _current_service(data_dir_provider, config_provider)
        result = await _run_query(lambda: service.get_trace(trace_id))
        return result  # type: ignore[return-value]

    @router.post("/cleanup", response_model=TraceCleanupResult)
    async def cleanup() -> TraceCleanupResult:
        config = config_provider()
        service = _current_service(data_dir_provider, config_provider)
        result = await _run_query(
            lambda: service.cleanup_traces(config.retention_days),
            timeout_seconds=60.0,
        )
        return result  # type: ignore[return-value]

    return router
