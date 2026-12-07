"""Long-term memory settings, lifecycle and diagnostics API."""
from dataclasses import asdict
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field

from codeharness.context.mem0_adapter import MemoryBackendError
from codeharness.context.memory import SensitiveMemoryError
from codeharness.context.runtime import (
    MemoryConfigurationError,
    build_memory_runtime,
    detect_embedding_dimensions,
    is_chat_completion_model,
    is_embedding_model,
)
from codeharness.infrastructure.models import MemoryScope, MemoryStatus
from codeharness.infrastructure.repositories import (
    MemoryJobRepository,
    MemoryRepository,
    MemorySettingsRepository,
    ModelConfigurationRepository,
    ProviderRepository,
    WorkspaceRepository,
)


class MemorySettingsUpdate(BaseModel):
    enabled: bool | None = None
    embedding_model_config_id: str | None = Field(default=None, max_length=200)
    embedding_dimensions: int | None = Field(default=None, ge=1, le=8192)
    extraction_model_config_id: str | None = Field(default=None, max_length=200)
    user_scope_id: str | None = Field(default=None, min_length=1, max_length=200)


class EmbeddingProbeRequest(BaseModel):
    embedding_model_config_id: str = Field(min_length=1, max_length=200)


class MemoryCreate(BaseModel):
    workspace_id: str
    content: str = Field(min_length=1, max_length=20000)
    scope: Literal["project", "user"] = "project"
    type: str = Field(default="semantic", min_length=1, max_length=80)
    session_id: str | None = None
    applicable_conditions: str | None = Field(default=None, max_length=4000)


class MemoryUpdate(BaseModel):
    workspace_id: str
    content: str = Field(min_length=1, max_length=20000)
    type: str | None = Field(default=None, min_length=1, max_length=80)
    applicable_conditions: str | None = Field(default=None, max_length=4000)


def _memory_dict(memory, score: float | None = None) -> dict:
    value = asdict(memory)
    value["scope"] = memory.scope.value
    value["status"] = memory.status.value
    if score is not None:
        value["score"] = score
    return value


def _job_dict(job) -> dict:
    value = asdict(job)
    value["status"] = job.status.value
    return value


def _model_dict(model, provider) -> dict:
    return {
        "id": model.id,
        "model_id": model.model_id,
        "display_name": model.display_name,
        "provider_id": model.provider_id,
        "provider_name": provider.name,
        "is_default": model.is_default,
    }


def make_memory_router(
    get_database,
    get_data_dir=lambda: Path.home() / ".codeharness",
) -> APIRouter:
    router = APIRouter(prefix="/api/memory")

    def database():
        value = get_database()
        if value is None:
            raise HTTPException(status_code=503, detail="数据库尚未初始化")
        return value

    async def require_workspace(session, workspace_id: str) -> None:
        if await WorkspaceRepository(session).get(workspace_id) is None:
            raise HTTPException(status_code=404, detail="工作空间不存在")

    @router.get("/settings")
    async def get_settings():
        async with database().get_session() as session:
            settings = await MemorySettingsRepository(session).get()
            await session.commit()
            providers = {
                provider.id: provider
                for provider in await ProviderRepository(session).list(
                    enabled_only=True
                )
            }
            models = [
                model
                for model in await ModelConfigurationRepository(session).list(
                    enabled_only=True
                )
                if model.provider_id in providers
            ]
        return {
            "id": settings.id,
            "enabled": settings.enabled,
            "embedding_model_config_id": settings.embedding_model_config_id,
            "embedding_dimensions": settings.embedding_dimensions,
            "extraction_model_config_id": settings.extraction_model_config_id,
            "user_scope_id": settings.user_scope_id,
            "embedding_models": [
                _model_dict(model, providers[model.provider_id])
                for model in models
                if is_embedding_model(model)
            ],
            "extraction_models": [
                _model_dict(model, providers[model.provider_id])
                for model in models
                if is_chat_completion_model(model)
            ],
        }

    @router.patch("/settings")
    async def update_settings(request: MemorySettingsUpdate):
        values = {
            key: value
            for key, value in request.model_dump().items()
            if key in request.model_fields_set
        }
        if "user_scope_id" in values:
            scope_id = values["user_scope_id"]
            if not isinstance(scope_id, str) or not scope_id.strip():
                raise HTTPException(status_code=422, detail="用户作用域不能为空")
            values["user_scope_id"] = scope_id.strip()
        async with database().get_session() as session:
            settings = await MemorySettingsRepository(session).update(**values)
            await session.flush()
            if settings.enabled:
                try:
                    runtime = await build_memory_runtime(
                        session,
                        Path(get_data_dir()),
                        require_enabled=True,
                    )
                    if runtime.config is not None:
                        await MemoryRepository(
                            session
                        ).reset_verified_for_embedding(
                            runtime.config.embedding_fingerprint
                        )
                except MemoryConfigurationError as error:
                    await session.rollback()
                    raise HTTPException(
                        status_code=422,
                        detail=str(error),
                    ) from error
            await session.commit()
        return await get_settings()

    @router.post("/settings/embedding-probe")
    async def probe_embedding(request: EmbeddingProbeRequest):
        async with database().get_session() as session:
            try:
                dimensions = await detect_embedding_dimensions(
                    session,
                    Path(get_data_dir()),
                    request.embedding_model_config_id,
                )
            except MemoryConfigurationError as error:
                raise HTTPException(status_code=422, detail=str(error)) from error
        settings = await update_settings(
            MemorySettingsUpdate(
                embedding_model_config_id=request.embedding_model_config_id,
                embedding_dimensions=dimensions,
            )
        )
        return {
            "embedding_model_config_id": request.embedding_model_config_id,
            "embedding_dimensions": dimensions,
            "settings": settings,
        }

    @router.get("")
    async def list_memories(
        workspace_id: str,
        scope: Literal["project", "user"] | None = None,
        status: Literal["candidate", "verified", "deprecated"] | None = None,
        limit: int = Query(default=200, ge=1, le=500),
    ):
        async with database().get_session() as session:
            await require_workspace(session, workspace_id)
            runtime = await build_memory_runtime(session, Path(get_data_dir()))
            memories = await runtime.service.list(
                workspace_id=workspace_id,
                scope=MemoryScope(scope) if scope else None,
                status=MemoryStatus(status) if status else None,
                limit=limit,
            )
        return {"memories": [_memory_dict(memory) for memory in memories]}

    @router.get("/stats")
    async def memory_stats(workspace_id: str):
        async with database().get_session() as session:
            await require_workspace(session, workspace_id)
            settings = await MemorySettingsRepository(session).get()
            return await MemoryRepository(session).metrics(
                workspace_id=workspace_id,
                user_scope_id=settings.user_scope_id,
            )

    @router.post("")
    async def remember(request: MemoryCreate):
        async with database().get_session() as session:
            await require_workspace(session, request.workspace_id)
            try:
                runtime = await build_memory_runtime(
                    session,
                    Path(get_data_dir()),
                    require_enabled=True,
                )
                memory = await runtime.service.remember(
                    workspace_id=request.workspace_id,
                    content=request.content,
                    memory_type=request.type,
                    scope=MemoryScope(request.scope),
                    source="user",
                    session_id=request.session_id,
                    applicable_conditions=request.applicable_conditions,
                )
                await session.commit()
            except SensitiveMemoryError as error:
                raise HTTPException(status_code=422, detail=str(error)) from error
            except (MemoryBackendError, MemoryConfigurationError, ValueError) as error:
                raise HTTPException(status_code=422, detail=str(error)) from error
        return _memory_dict(memory)

    @router.post("/{memory_id}/verify")
    async def verify_memory(memory_id: str, workspace_id: str):
        async with database().get_session() as session:
            await require_workspace(session, workspace_id)
            try:
                runtime = await build_memory_runtime(
                    session,
                    Path(get_data_dir()),
                    require_enabled=True,
                )
                memory = await runtime.service.verify(memory_id, workspace_id)
                await session.commit()
            except (MemoryBackendError, MemoryConfigurationError, ValueError) as error:
                raise HTTPException(status_code=422, detail=str(error)) from error
        return _memory_dict(memory)

    @router.patch("/{memory_id}")
    async def update_memory(memory_id: str, request: MemoryUpdate):
        async with database().get_session() as session:
            await require_workspace(session, request.workspace_id)
            runtime = await build_memory_runtime(session, Path(get_data_dir()))
            try:
                memory = await runtime.service.edit(
                    memory_id,
                    request.workspace_id,
                    content=request.content,
                    memory_type=request.type,
                    applicable_conditions=request.applicable_conditions,
                )
                await session.commit()
            except (MemoryBackendError, MemoryConfigurationError, ValueError) as error:
                raise HTTPException(status_code=422, detail=str(error)) from error
        return _memory_dict(memory)

    @router.delete("/{memory_id}", status_code=204)
    async def delete_memory(memory_id: str, workspace_id: str):
        async with database().get_session() as session:
            await require_workspace(session, workspace_id)
            runtime = await build_memory_runtime(session, Path(get_data_dir()))
            try:
                deleted = await runtime.service.delete(memory_id, workspace_id)
                await session.commit()
            except (MemoryBackendError, MemoryConfigurationError) as error:
                raise HTTPException(status_code=503, detail=str(error)) from error
        if not deleted:
            raise HTTPException(status_code=404, detail="记忆不存在")

    @router.get("/search")
    async def search_memories(
        workspace_id: str,
        query: str = Query(min_length=1, max_length=10000),
        scope: Literal["project", "user"] = "project",
        limit: int = Query(default=10, ge=1, le=50),
    ):
        async with database().get_session() as session:
            await require_workspace(session, workspace_id)
            runtime = await build_memory_runtime(session, Path(get_data_dir()))
            results = await runtime.service.search(
                query=query,
                workspace_id=workspace_id,
                scope=MemoryScope(scope),
                limit=limit,
            )
        return {
            "memories": [
                _memory_dict(memory, score=score)
                for memory, score in results
            ]
        }

    @router.get("/jobs")
    async def list_jobs(
        workspace_id: str | None = None,
        limit: int = Query(default=50, ge=1, le=200),
    ):
        async with database().get_session() as session:
            jobs = await MemoryJobRepository(session).list_recent(
                workspace_id=workspace_id,
                limit=limit,
            )
        return {"jobs": [_job_dict(job) for job in jobs]}

    @router.post("/jobs/{job_id}/retry")
    async def retry_job(job_id: str):
        async with database().get_session() as session:
            job = await MemoryJobRepository(session).retry(job_id)
            await session.commit()
        if job is None:
            raise HTTPException(
                status_code=409,
                detail="仅失败状态的任务可以重试",
            )
        return _job_dict(job)

    return router
