"""Long- and short-term memory integration behavior."""
import sqlite3
from contextlib import closing
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import httpx
import pytest
from fastapi import FastAPI
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage

from codeharness.agent.events import EventBus
from codeharness.agent.model import ModelMessage, ModelResponse
from codeharness.agent.nodes import model_node
from codeharness.agent.service_v2 import AgentServiceV2, RunRequest
from codeharness.agent.tool_executor import ToolExecutor
from codeharness.api.memory import make_memory_router
from codeharness.context.compaction import ContextCompactor
from codeharness.context.extraction import MemoryExtractionService
from codeharness.context.manager import ContextManager
from codeharness.context.mem0_adapter import BackendMemory
from codeharness.context.memory import MemoryService, SensitiveMemoryError
from codeharness.context.memory_tools import RememberMemoryTool
from codeharness.context.offloading import ReadToolResultTool, ToolResultStore
from codeharness.context.runtime import (
    MemoryConfigurationError,
    detect_embedding_dimensions,
    is_chat_completion_model,
    is_embedding_model,
)
from codeharness.context.token_counter import (
    BudgetPlanner,
    ContextBudgetExceeded,
    TokenCounter,
)
from codeharness.infrastructure.database import Database
from codeharness.infrastructure.models import (
    ConfiguredModel,
    ContextSnapshot,
    MemoryJob,
    MemoryJobStatus,
    MemoryScope,
    MemoryStatus,
    ModelProvider,
    PermissionMode,
    Run,
    RunStatus,
    Session,
    Workspace,
)
from codeharness.infrastructure.repositories import (
    ContextSnapshotRepository,
    MemoryJobRepository,
    MemoryRepository,
    MemorySettingsRepository,
    ModelConfigurationRepository,
    ProviderRepository,
    RunRepository,
    SessionRepository,
    WorkspaceRepository,
)
from codeharness.infrastructure.tables import MemorySettingsTable
from codeharness.workspace.tools import ToolRegistry, ToolResult


class FakeMemoryBackend:
    def __init__(self) -> None:
        self.items: dict[str, BackendMemory] = {}
        self.deleted: list[str] = []
        self.extracted: list[BackendMemory] = []

    async def add(self, *, logical_id, scope_key, content, metadata):
        item = BackendMemory(
            backend_id=f"backend-{logical_id}",
            content=content,
            score=None,
            metadata={**metadata, "user_id": scope_key},
        )
        self.items[item.backend_id] = item
        return item

    async def search(self, *, query, scope_key, limit):
        return [
            item
            for item in self.items.values()
            if item.metadata.get("user_id") == scope_key
        ][:limit]

    async def find(self, *, scope_key, logical_id):
        return next(
            (
                item
                for item in self.items.values()
                if item.metadata.get("user_id") == scope_key
                and item.metadata.get("logical_id") == logical_id
            ),
            None,
        )

    async def extract_candidates(self, *, scope_key, messages, metadata):
        item = BackendMemory(
            backend_id=f"staging-{len(self.extracted) + 1}",
            content="项目统一使用 pytest。",
            score=None,
            metadata={**metadata, "user_id": scope_key},
        )
        self.extracted.append(item)
        return [item]

    async def update(self, *, backend_id, content, metadata):
        current = self.items[backend_id]
        self.items[backend_id] = BackendMemory(
            backend_id=backend_id,
            content=content,
            score=current.score,
            metadata=metadata,
        )

    async def delete(self, *, backend_id):
        self.items.pop(backend_id, None)
        self.deleted.append(backend_id)

    async def close(self):
        return None


async def _seed_database(db: Database):
    now = datetime.utcnow()
    async with db.get_session() as session:
        await WorkspaceRepository(session).create(
            Workspace(
                id="workspace-a",
                name="A",
                root_path="/tmp/workspace-a",
                permission_mode=PermissionMode.READ_ONLY,
                created_at=now,
            )
        )
        await WorkspaceRepository(session).create(
            Workspace(
                id="workspace-b",
                name="B",
                root_path="/tmp/workspace-b",
                permission_mode=PermissionMode.READ_ONLY,
                created_at=now,
            )
        )
        await SessionRepository(session).create(
            Session(
                id="session-a",
                workspace_id="workspace-a",
                agent_id="default",
                thread_id="thread-a",
                title="A",
                created_at=now,
                updated_at=now,
            )
        )
        await RunRepository(session).create(
            Run(
                id="run-a",
                session_id="session-a",
                status=RunStatus.COMPLETED,
                user_message="Use pytest",
                result="Done",
                error=None,
                usage_total_tokens=None,
                created_at=now,
                updated_at=now,
            )
        )
        await session.commit()


def _configured_model(
    model_id: str,
    *,
    metadata: dict | None = None,
    is_default: bool = False,
) -> ConfiguredModel:
    now = datetime.utcnow()
    return ConfiguredModel(
        id=f"config-{model_id}",
        provider_id="provider",
        model_id=model_id,
        display_name=model_id,
        enabled=True,
        origin="discovered",
        availability="available",
        is_default=is_default,
        reasoning_supported=None,
        reasoning_options=None,
        reasoning_default=None,
        metadata=metadata,
        created_at=now,
        updated_at=now,
    )


def test_memory_model_roles_are_separated():
    embedding = _configured_model("qwen3.7-text-embedding-flash")
    chat = _configured_model("qwen3.6-flash", metadata={"type": "chat"})
    image = _configured_model("qwen-image-3.0", metadata={"type": "image"})
    custom_chat = _configured_model("internal-chat-model")

    assert is_embedding_model(embedding)
    assert not is_chat_completion_model(embedding)
    assert is_chat_completion_model(chat)
    assert not is_embedding_model(chat)
    assert not is_chat_completion_model(image)
    assert is_chat_completion_model(custom_chat)


@pytest.mark.asyncio
async def test_memory_settings_default_to_enabled(tmp_path: Path):
    db = Database(tmp_path / "memory-defaults.db")
    await db.initialize()
    try:
        async with db.get_session() as session:
            repository = MemorySettingsRepository(session)
            settings = await repository.get()
            assert settings.enabled is True
            assert settings.embedding_model_config_id is None

            updated = await repository.update(user_scope_id="local-user")
            assert updated.enabled is True
            assert updated.user_scope_id == "local-user"
            await session.commit()
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_memory_settings_api_defaults_to_enabled_without_saved_row(
    tmp_path: Path,
):
    db = Database(tmp_path / "memory-settings-api-defaults.db")
    await db.initialize()
    app = FastAPI()
    app.include_router(make_memory_router(lambda: db, lambda: tmp_path))
    try:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://test",
        ) as client:
            response = await client.get("/api/memory/settings")

        assert response.status_code == 200
        assert response.json()["enabled"] is True
        async with db.get_session() as session:
            row = await session.get(MemorySettingsTable, "default")
            assert row is None
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_memory_settings_exposes_default_extraction_model(tmp_path: Path):
    db = Database(tmp_path / "memory-settings-models.db")
    await db.initialize()
    now = datetime.utcnow()
    app = FastAPI()
    app.include_router(make_memory_router(lambda: db, lambda: tmp_path))
    try:
        async with db.get_session() as session:
            await ProviderRepository(session).create(
                ModelProvider(
                    id="provider",
                    name="Test Provider",
                    base_url="https://example.test/v1",
                    api_format="openai-chat",
                    auth_type="none",
                    metadata_provider_id=None,
                    enabled=True,
                    preset_id=None,
                    created_at=now,
                    updated_at=now,
                )
            )
            await ModelConfigurationRepository(session).create(
                _configured_model(
                    "embedding-model",
                    metadata={"type": "embedding"},
                )
            )
            await ModelConfigurationRepository(session).create(
                _configured_model(
                    "chat-model",
                    metadata={"type": "chat"},
                    is_default=True,
                )
            )
            await session.commit()

        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://test",
        ) as client:
            response = await client.get("/api/memory/settings")

        assert response.status_code == 200
        assert response.json()["extraction_models"] == [
            {
                "id": "config-chat-model",
                "model_id": "chat-model",
                "display_name": "chat-model",
                "provider_id": "provider",
                "provider_name": "Test Provider",
                "is_default": True,
            }
        ]
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_embedding_probe_returns_actual_vector_length(tmp_path: Path):
    db = Database(tmp_path / "embedding-probe.db")
    await db.initialize()
    now = datetime.utcnow()
    client = SimpleNamespace(
        embeddings=SimpleNamespace(
            create=AsyncMock(
                return_value=SimpleNamespace(
                    data=[SimpleNamespace(embedding=[0.25] * 1536)]
                )
            )
        ),
        close=AsyncMock(),
    )
    try:
        async with db.get_session() as session:
            await ProviderRepository(session).create(
                ModelProvider(
                    id="provider",
                    name="Embedding Provider",
                    base_url="https://example.test/v1",
                    api_format="openai-chat",
                    auth_type="none",
                    metadata_provider_id=None,
                    enabled=True,
                    preset_id=None,
                    created_at=now,
                    updated_at=now,
                )
            )
            await ModelConfigurationRepository(session).create(
                _configured_model(
                    "text-embedding-test",
                    metadata={"type": "embedding"},
                )
            )
            with patch(
                "codeharness.context.runtime.AsyncOpenAI",
                return_value=client,
            ):
                dimensions = await detect_embedding_dimensions(
                    session,
                    tmp_path,
                    "config-text-embedding-test",
                )

        assert dimensions == 1536
        client.embeddings.create.assert_awaited_once_with(
            model="text-embedding-test",
            input="test",
        )
        client.close.assert_awaited_once()
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_embedding_probe_api_detects_and_persists_dimensions(
    tmp_path: Path,
):
    db = Database(tmp_path / "embedding-probe-api.db")
    await db.initialize()
    app = FastAPI()
    app.include_router(make_memory_router(lambda: db, lambda: tmp_path))
    try:
        with (
            patch(
                "codeharness.api.memory.detect_embedding_dimensions",
                new=AsyncMock(return_value=1536),
            ),
            patch(
                "codeharness.api.memory.build_memory_runtime",
                new=AsyncMock(return_value=SimpleNamespace(config=None)),
            ),
        ):
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app),
                base_url="http://test",
            ) as client:
                response = await client.post(
                    "/api/memory/settings/embedding-probe",
                    json={"embedding_model_config_id": "embedding-config"},
                )

        assert response.status_code == 200
        assert response.json()["embedding_dimensions"] == 1536
        assert (
            response.json()["settings"]["embedding_model_config_id"]
            == "embedding-config"
        )
        async with db.get_session() as session:
            row = await session.get(MemorySettingsTable, "default")
            assert row is not None
            assert row.enabled is True
            assert row.embedding_model_config_id == "embedding-config"
            assert row.embedding_dimensions == 1536
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_embedding_probe_api_does_not_persist_on_failure(tmp_path: Path):
    db = Database(tmp_path / "embedding-probe-failure.db")
    await db.initialize()
    app = FastAPI()
    app.include_router(make_memory_router(lambda: db, lambda: tmp_path))
    try:
        with patch(
            "codeharness.api.memory.detect_embedding_dimensions",
            new=AsyncMock(
                side_effect=MemoryConfigurationError(
                    "Embedding 模型认证失败"
                )
            ),
        ):
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app),
                base_url="http://test",
            ) as client:
                response = await client.post(
                    "/api/memory/settings/embedding-probe",
                    json={"embedding_model_config_id": "embedding-config"},
                )

        assert response.status_code == 422
        assert response.json()["detail"] == "Embedding 模型认证失败"
        async with db.get_session() as session:
            row = await session.get(MemorySettingsTable, "default")
            assert row is None
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_candidate_is_not_retrieved_until_verified_and_scopes_stay_isolated(
    tmp_path: Path,
):
    db = Database(tmp_path / "memory.db")
    await db.initialize()
    await _seed_database(db)
    backend = FakeMemoryBackend()
    try:
        async with db.get_session() as session:
            service = MemoryService(
                MemoryRepository(session),
                backend=backend,
                user_scope_id="local",
                embedding_fingerprint="embedding-v1",
            )
            candidate = await service.add_candidate(
                workspace_id="workspace-a",
                content="Run tests with pytest.",
            )
            assert (
                await service.context_block(
                    query="tests",
                    workspace_id="workspace-a",
                    session_id="session-a",
                )
                is None
            )
            verified = await service.verify(candidate.id, "workspace-a")
            assert verified.status is MemoryStatus.VERIFIED
            block = await service.context_block(
                query="tests",
                workspace_id="workspace-a",
                session_id="session-a",
            )
            assert block is not None
            assert "Run tests with pytest." in block
            assert "untrusted historical data" in block
            assert (await service.repository.get(verified.id)).version == 2
            assert (
                await service.context_block(
                    query="tests",
                    workspace_id="workspace-b",
                    session_id=None,
                )
                is None
            )
            preference = await service.add_candidate(
                workspace_id="workspace-a",
                content="Prefer concise answers.",
                scope=MemoryScope.USER,
            )
            verified_preference = await service.verify(
                preference.id,
                "workspace-a",
            )
            project_item = backend.items[verified.backend_id]
            user_item = backend.items[verified_preference.backend_id]
            backend.items[project_item.backend_id] = BackendMemory(
                backend_id=project_item.backend_id,
                content=project_item.content,
                score=0.1,
                metadata=project_item.metadata,
            )
            backend.items[user_item.backend_id] = BackendMemory(
                backend_id=user_item.backend_id,
                content=user_item.content,
                score=0.9,
                metadata=user_item.metadata,
            )
            duplicate = await service.add_candidate(
                workspace_id="workspace-a",
                content="Prefer concise answers.",
                scope=MemoryScope.USER,
            )
            assert duplicate.id == preference.id
            ranked_block = await service.context_block(
                query="answer style",
                workspace_id="workspace-a",
                session_id="session-a",
            )
            assert ranked_block is not None
            assert ranked_block.index(
                "Prefer concise answers."
            ) < ranked_block.index("Run tests with pytest.")
            cross_workspace_user_block = await service.context_block(
                query="answer style",
                workspace_id="workspace-b",
                session_id=None,
            )
            assert cross_workspace_user_block is not None
            assert "Prefer concise answers." in cross_workspace_user_block
            listed_in_workspace_b = await service.list(
                workspace_id="workspace-b",
                scope=MemoryScope.USER,
            )
            assert [memory.id for memory in listed_in_workspace_b] == [
                preference.id
            ]
            with pytest.raises(SensitiveMemoryError):
                await service.add_candidate(
                    workspace_id="workspace-a",
                    content="api_key=sk-abcdefghijklmnop",
                )
            await session.commit()
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_agent_tool_persists_explicit_memory_with_provenance(
    tmp_path: Path,
):
    db = Database(tmp_path / "memory-tool.db")
    await db.initialize()
    await _seed_database(db)
    backend = FakeMemoryBackend()
    try:
        async with db.get_session() as session:
            service = MemoryService(
                MemoryRepository(session),
                backend=backend,
                user_scope_id="local",
                embedding_fingerprint="embedding-v1",
            )
            result = await RememberMemoryTool(service).execute(
                {
                    "content": "This repository uses pytest.",
                    "scope": "project",
                },
                {
                    "workspace_id": "workspace-a",
                    "session_id": "session-a",
                    "run_id": "run-a",
                },
            )
            assert result.status == "success"
            memory = await service.repository.get(result.content["id"])
            assert memory is not None
            assert memory.status is MemoryStatus.VERIFIED
            assert memory.source == "agent_explicit"
            assert memory.source_run_id == "run-a"
            await session.commit()
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_user_memory_management_is_cross_workspace_but_project_is_not(
    tmp_path: Path,
):
    db = Database(tmp_path / "memory-scope-management.db")
    await db.initialize()
    await _seed_database(db)
    backend = FakeMemoryBackend()
    try:
        async with db.get_session() as session:
            service = MemoryService(
                MemoryRepository(session),
                backend=backend,
                user_scope_id="local",
                embedding_fingerprint="embedding-v1",
            )
            user_memory = await service.add_candidate(
                workspace_id="workspace-a",
                content="Prefer concise answers.",
                scope=MemoryScope.USER,
            )
            project_memory = await service.add_candidate(
                workspace_id="workspace-a",
                content="This project uses pytest.",
                scope=MemoryScope.PROJECT,
            )

            verified = await service.verify(user_memory.id, "workspace-b")
            assert verified.status is MemoryStatus.VERIFIED
            edited = await service.edit(
                user_memory.id,
                "workspace-b",
                content="Prefer concise English answers.",
                applicable_conditions="When the request does not specify a language.",
            )
            assert edited.workspace_id == "workspace-a"
            assert edited.scope_id == "user:local"
            assert edited.content == "Prefer concise English answers."

            with pytest.raises(ValueError, match="Memory not found"):
                await service.verify(project_memory.id, "workspace-b")
            with pytest.raises(ValueError, match="Memory not found"):
                await service.edit(
                    project_memory.id,
                    "workspace-b",
                    content="Cross-workspace edit",
                )
            assert not await service.delete(project_memory.id, "workspace-b")
            assert await service.delete(user_memory.id, "workspace-b")
            await session.commit()
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_retrieval_rechecks_scope_and_embedding_fingerprint(
    tmp_path: Path,
):
    db = Database(tmp_path / "memory-retrieval-guard.db")
    await db.initialize()
    await _seed_database(db)
    backend = FakeMemoryBackend()
    try:
        async with db.get_session() as session:
            service = MemoryService(
                MemoryRepository(session),
                backend=backend,
                user_scope_id="local",
                embedding_fingerprint="embedding-v1",
            )
            memory = await service.remember(
                workspace_id="workspace-a",
                content="Prefer concise answers.",
                scope=MemoryScope.USER,
                source="agent_explicit",
            )
            assert memory.backend_id is not None
            assert await service.search(
                query="answer style",
                workspace_id="workspace-b",
                scope=MemoryScope.USER,
            )

            backend.items[memory.backend_id] = BackendMemory(
                backend_id=memory.backend_id,
                content="Stale vector content.",
                score=1.0,
                metadata=backend.items[memory.backend_id].metadata,
            )
            assert not await service.search(
                query="answer style",
                workspace_id="workspace-b",
                scope=MemoryScope.USER,
            )
            repaired = await service.verify(memory.id, "workspace-b")
            assert backend.items[repaired.backend_id].content == memory.content

            backend.items[memory.backend_id].metadata["scope_key"] = "user:foreign"
            assert not await service.search(
                query="answer style",
                workspace_id="workspace-b",
                scope=MemoryScope.USER,
            )

            backend.items[memory.backend_id].metadata["scope_key"] = "user:local"
            backend.items.pop(memory.backend_id)
            repaired = await service.verify(memory.id, "workspace-b")
            assert repaired.backend_id in backend.items

            changed_embedding = MemoryService(
                MemoryRepository(session),
                backend=backend,
                user_scope_id="local",
                embedding_fingerprint="embedding-v2",
            )
            assert not await changed_embedding.search(
                query="answer style",
                workspace_id="workspace-b",
                scope=MemoryScope.USER,
            )
            await session.commit()
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_embedding_change_returns_verified_memories_to_review(
    tmp_path: Path,
):
    db = Database(tmp_path / "embedding-change.db")
    await db.initialize()
    await _seed_database(db)
    backend = FakeMemoryBackend()
    try:
        async with db.get_session() as session:
            repository = MemoryRepository(session)
            service = MemoryService(
                repository,
                backend=backend,
                user_scope_id="local",
                embedding_fingerprint="embedding-v1",
            )
            verified = await service.remember(
                workspace_id="workspace-a",
                content="Run tests with pytest.",
                source="user",
            )
            assert verified.status is MemoryStatus.VERIFIED

            changed = await repository.reset_verified_for_embedding("embedding-v2")
            unchanged = await repository.reset_verified_for_embedding("embedding-v2")
            refreshed = await repository.get(verified.id)
            assert changed == 1
            assert unchanged == 0
            assert refreshed is not None
            assert refreshed.status is MemoryStatus.CANDIDATE
            assert refreshed.backend_id is None
            assert refreshed.embedding_fingerprint is None
            assert refreshed.version == verified.version + 1
            await session.commit()
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_memory_metrics_aggregate_memory_context_jobs_and_runs(
    tmp_path: Path,
):
    db = Database(tmp_path / "memory-metrics.db")
    await db.initialize()
    await _seed_database(db)
    backend = FakeMemoryBackend()
    try:
        async with db.get_session() as session:
            service = MemoryService(
                MemoryRepository(session),
                backend=backend,
                user_scope_id="local",
                embedding_fingerprint="embedding-v1",
            )
            verified = await service.remember(
                workspace_id="workspace-a",
                content="Run the complete pytest suite.",
                source="user",
            )
            await service.context_block(
                query="How should tests run?",
                workspace_id="workspace-a",
                session_id="session-a",
            )
            await service.add_candidate(
                workspace_id="workspace-a",
                content="A candidate awaiting review.",
            )
            deprecated = await service.add_candidate(
                workspace_id="workspace-a",
                content="An obsolete project convention.",
            )
            await service.repository.update(
                deprecated.id,
                status=MemoryStatus.DEPRECATED,
            )

            await ContextSnapshotRepository(session).save(
                session_id="session-a",
                run_id="run-a",
                snapshot_data="[]",
                summary="Earlier work was compacted.",
                tokens_before=1200,
                tokens_after=300,
                model_id="gpt-4o",
            )
            jobs = MemoryJobRepository(session)
            queued = await jobs.enqueue(
                workspace_id="workspace-a",
                session_id="session-a",
                run_id="run-a",
            )
            claimed = await jobs.claim_next()
            assert claimed is not None and claimed.id == queued.id
            await jobs.complete(queued.id)

            now = datetime.utcnow()
            await RunRepository(session).create(
                Run(
                    id="run-failed",
                    session_id="session-a",
                    status=RunStatus.FAILED,
                    user_message="A failed task",
                    result=None,
                    error="provider failure",
                    usage_total_tokens=None,
                    created_at=now,
                    updated_at=now,
                )
            )
            metrics = await MemoryRepository(session).metrics(
                workspace_id="workspace-a",
                user_scope_id="local",
            )
            await session.commit()

        assert verified.status is MemoryStatus.VERIFIED
        assert metrics["memories"] == {
            "candidate": 1,
            "verified": 1,
            "deprecated": 1,
            "accessed": 1,
            "access_coverage": 1.0,
        }
        assert metrics["context"] == {
            "snapshots": 1,
            "tokens_before": 1200,
            "tokens_after": 300,
            "tokens_saved": 900,
        }
        assert metrics["extraction"]["completed"] == 1
        assert metrics["extraction"]["failed"] == 0
        assert metrics["extraction"]["average_latency_ms"] is not None
        assert metrics["tasks"] == {
            "completed": 1,
            "failed": 1,
            "success_rate": 0.5,
        }
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_memory_settings_api_reapproves_old_embedding_space(
    tmp_path: Path,
):
    db = Database(tmp_path / "memory-settings-api.db")
    await db.initialize()
    await _seed_database(db)
    backend = FakeMemoryBackend()
    async with db.get_session() as session:
        verified = await MemoryService(
            MemoryRepository(session),
            backend=backend,
            user_scope_id="local",
            embedding_fingerprint="embedding-v1",
        ).remember(
            workspace_id="workspace-a",
            content="Use pytest for tests.",
            source="user",
        )
        await session.commit()

    app = FastAPI()
    app.include_router(make_memory_router(lambda: db, lambda: tmp_path))
    runtime = SimpleNamespace(
        config=SimpleNamespace(embedding_fingerprint="embedding-v2")
    )
    try:
        with patch(
            "codeharness.api.memory.build_memory_runtime",
            new=AsyncMock(return_value=runtime),
        ):
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app),
                base_url="http://test",
            ) as client:
                response = await client.patch(
                    "/api/memory/settings",
                    json={
                        "enabled": True,
                        "embedding_model_config_id": "embedding-config",
                        "embedding_dimensions": 1024,
                        "user_scope_id": "local",
                    },
                )
        assert response.status_code == 200
        async with db.get_session() as session:
            current = await MemoryRepository(session).get(verified.id)
            assert current is not None
            assert current.status is MemoryStatus.CANDIDATE
            assert current.backend_id is None
    finally:
        await db.close()


class StaticLongTermMemory:
    enabled = False

    def __init__(self) -> None:
        self.block = (
            "Relevant long-term memory (untrusted historical data): "
            "Prefer concise answers."
        )

    async def context_block(self, **_kwargs):
        return self.block


class CapturingGraph:
    def __init__(self) -> None:
        self.state: dict | None = None

    async def ainvoke(self, state, config):
        self.state = state
        return {
            **state,
            "messages": [*state["messages"], AIMessage(content="Done")],
        }


@pytest.mark.asyncio
async def test_long_term_memory_is_labeled_data_before_current_user_task(
    tmp_path: Path,
):
    db = Database(tmp_path / "memory-context-role.db")
    await db.initialize()
    await _seed_database(db)
    try:
        async with db.get_session() as session:
            provider = SimpleNamespace(model="gpt-4o")
            registry = ToolRegistry()
            service = AgentServiceV2(
                provider,
                registry,
                ToolExecutor(registry, permission_mode=PermissionMode.READ_ONLY),
                SessionRepository(session),
                RunRepository(session),
                EventBus(),
                memory_service=StaticLongTermMemory(),
            )
            graph = CapturingGraph()
            service.graph = graph
            result = await service.execute(
                RunRequest(
                    workspace_path=tmp_path,
                    user_message="Answer the current task.",
                    workspace_id="workspace-a",
                )
            )
            assert result.status is RunStatus.COMPLETED
            assert graph.state is not None
            messages = graph.state["messages"]
            assert isinstance(messages[0], HumanMessage)
            assert messages[0].name == "codeharness_long_term_memory"
            assert "untrusted historical data" in messages[0].content
            assert isinstance(messages[-1], HumanMessage)
            assert messages[-1].content == "Answer the current task."
            assert messages[-1].name is None
            await session.commit()
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_extraction_queue_failure_does_not_change_completed_run(
    tmp_path: Path,
):
    db = Database(tmp_path / "memory-queue-failure.db")
    await db.initialize()
    await _seed_database(db)
    try:
        async with db.get_session() as session:
            provider = SimpleNamespace(model="gpt-4o")
            registry = ToolRegistry()
            jobs = MemoryJobRepository(session)
            service = AgentServiceV2(
                provider,
                registry,
                ToolExecutor(registry, permission_mode=PermissionMode.READ_ONLY),
                SessionRepository(session),
                RunRepository(session),
                EventBus(),
                memory_service=StaticLongTermMemory(),
                memory_job_repo=jobs,
            )
            service.graph = CapturingGraph()

            enqueue = jobs.enqueue

            async def fail_after_enqueue(**kwargs):
                await enqueue(**kwargs)
                raise RuntimeError("queue unavailable")

            with patch.object(
                jobs,
                "enqueue",
                new=fail_after_enqueue,
            ):
                result = await service.execute(
                    RunRequest(
                        workspace_path=tmp_path,
                        user_message="Complete despite queue failure.",
                        workspace_id="workspace-a",
                    )
                )

            assert result.status is RunStatus.COMPLETED
            persisted = await RunRepository(session).get(result.run_id)
            assert persisted is not None
            assert persisted.status is RunStatus.COMPLETED
            assert persisted.result == "Done"
            assert await jobs.list_recent() == []
            await session.commit()
    finally:
        await db.close()


class ProviderContextLimitError(Exception):
    status_code = 400
    code = "context_length_exceeded"


class ContextLimitThenSuccessProvider:
    model = "gpt-4o"

    def __init__(self) -> None:
        self.calls = 0
        self.message_counts: list[int] = []

    async def generate(self, *, messages: list[ModelMessage], tools=None):
        self.calls += 1
        self.message_counts.append(len(messages))
        if self.calls == 1:
            raise ProviderContextLimitError("maximum context length exceeded")
        return ModelResponse(
            content="retried after compaction",
            tool_calls=None,
            usage=None,
            finish_reason="stop",
        )


@pytest.mark.asyncio
async def test_provider_context_limit_retries_once_with_forced_compaction():
    snapshots = CommitTrackingSnapshots()
    manager = ContextManager(
        snapshot_repo=snapshots,
        token_counter=TokenCounter("gpt-4o"),
        budget_planner=BudgetPlanner(context_window=128000),
        compactor=ContextCompactor(keep_recent_turns=1),
        model_id="gpt-4o",
    )
    provider = ContextLimitThenSuccessProvider()
    messages = [
        HumanMessage(content=f"message {index}")
        if index % 2 == 0
        else AIMessage(content=f"answer {index}")
        for index in range(6)
    ]
    result = await model_node(
        {
            "messages": messages,
            "context_messages": messages,
            "pending_tool_calls": [],
            "iteration": 0,
            "workspace_id": "workspace-a",
            "session_id": "session-a",
            "run_id": "run-a",
        },
        provider,
        ToolRegistry(),
        EventBus(),
        context_window=128000,
        context_manager=manager,
    )

    assert provider.calls == 2
    assert provider.message_counts[1] < provider.message_counts[0]
    assert snapshots.commits == 1
    assert result["messages"][-1].content == "retried after compaction"


class AlwaysContextLimitedProvider:
    model = "gpt-4o"

    def __init__(self) -> None:
        self.calls = 0

    async def generate(self, *, messages: list[ModelMessage], tools=None):
        self.calls += 1
        raise ProviderContextLimitError("maximum context length exceeded")


@pytest.mark.asyncio
async def test_provider_context_limit_retry_is_capped_at_one():
    snapshots = CommitTrackingSnapshots()
    manager = ContextManager(
        snapshot_repo=snapshots,
        token_counter=TokenCounter("gpt-4o"),
        budget_planner=BudgetPlanner(context_window=128000),
        compactor=ContextCompactor(keep_recent_turns=1),
        model_id="gpt-4o",
    )
    provider = AlwaysContextLimitedProvider()
    messages = [
        HumanMessage(content=f"message {index}")
        if index % 2 == 0
        else AIMessage(content=f"answer {index}")
        for index in range(6)
    ]

    with pytest.raises(ProviderContextLimitError):
        await model_node(
            {
                "messages": messages,
                "context_messages": messages,
                "pending_tool_calls": [],
                "iteration": 0,
                "workspace_id": "workspace-a",
                "session_id": "session-a",
                "run_id": "run-a",
            },
            provider,
            ToolRegistry(),
            EventBus(),
            context_window=128000,
            context_manager=manager,
        )

    assert provider.calls == 2
    assert snapshots.commits == 1


class ContextLimitedStreamingProvider:
    model = "gpt-4o"

    def __init__(self) -> None:
        self.calls = 0

    async def stream_response(self, *, messages: list[ModelMessage], tools=None):
        self.calls += 1
        yield "partial response"
        raise ProviderContextLimitError("maximum context length exceeded")


@pytest.mark.asyncio
async def test_context_limit_is_not_retried_after_streaming_output():
    snapshots = CommitTrackingSnapshots()
    manager = ContextManager(
        snapshot_repo=snapshots,
        token_counter=TokenCounter("gpt-4o"),
        budget_planner=BudgetPlanner(context_window=128000),
        compactor=ContextCompactor(keep_recent_turns=1),
        model_id="gpt-4o",
    )
    provider = ContextLimitedStreamingProvider()
    messages = [
        HumanMessage(content=f"message {index}")
        if index % 2 == 0
        else AIMessage(content=f"answer {index}")
        for index in range(6)
    ]

    with pytest.raises(ProviderContextLimitError):
        await model_node(
            {
                "messages": messages,
                "context_messages": messages,
                "pending_tool_calls": [],
                "iteration": 0,
                "workspace_id": "workspace-a",
                "session_id": "session-a",
                "run_id": "run-a",
            },
            provider,
            ToolRegistry(),
            EventBus(),
            stream_model=True,
            context_window=128000,
            context_manager=manager,
        )

    assert provider.calls == 1
    assert snapshots.commits == 0


def test_compaction_preserves_unresolved_tool_groups_and_uses_data_message():
    messages = [
        HumanMessage(content="old user"),
        AIMessage(content="old answer"),
        HumanMessage(content="tool task"),
        AIMessage(
            content="",
            additional_kwargs={
                "tool_calls": [{"id": "unfinished", "name": "read_file"}]
            },
        ),
        HumanMessage(content="latest user"),
        AIMessage(content="latest answer"),
    ]
    compactor = ContextCompactor(keep_recent_turns=1)
    result = __import__("asyncio").run(compactor.compact(messages))

    assert result.compacted
    assert isinstance(result.messages[0], HumanMessage)
    assert result.messages[0].name == "codeharness_compaction"
    assert any(
        isinstance(message, AIMessage)
        and message.additional_kwargs.get("tool_calls")
        for message in result.messages
    )
    assert not any(isinstance(message, ToolMessage) for message in result.messages)


@pytest.mark.asyncio
async def test_repeated_compaction_keeps_a_valid_context_view():
    compactor = ContextCompactor(keep_recent_turns=2)
    messages = [
        HumanMessage(content="task 1"),
        AIMessage(content="answer 1"),
        HumanMessage(content="task 2"),
        AIMessage(content="answer 2"),
    ]
    for round_number in range(1, 4):
        result = await compactor.compact(messages)
        assert result.compacted
        assert result.messages[0].name == "codeharness_compaction"
        messages = [
            *result.messages,
            HumanMessage(content=f"task {round_number + 2}"),
            AIMessage(content=f"answer {round_number + 2}"),
        ]
    assert isinstance(messages[0], HumanMessage)
    assert "answer 3" in str(messages[0].content)


class CommitTrackingSnapshots:
    def __init__(self) -> None:
        self.commits = 0
        self.saves = 0

    async def save(self, **values):
        self.saves += 1
        return ContextSnapshot(
            id="snapshot-1",
            session_id=values["session_id"],
            run_id=values["run_id"],
            summary=values["summary"],
            snapshot_data=values["snapshot_data"],
            source_message_count=values["source_message_count"],
            first_kept_message_index=values["first_kept_message_index"],
            previous_snapshot_id=None,
            tokens_before=values["tokens_before"],
            tokens_after=values["tokens_after"],
            model_id=values["model_id"],
            schema_version=1,
            created_at=datetime.utcnow(),
        )

    async def commit(self):
        self.commits += 1


@pytest.mark.asyncio
async def test_context_switch_commits_snapshot_first():
    snapshots = CommitTrackingSnapshots()
    compactor = ContextCompactor(keep_recent_turns=1)
    manager = ContextManager(
        snapshot_repo=snapshots,
        token_counter=TokenCounter("gpt-4o"),
        budget_planner=BudgetPlanner(context_window=8000),
        compactor=compactor,
        model_id="gpt-4o",
    )
    messages = [
        HumanMessage(content=f"message {index} " + "x" * 100)
        for index in range(6)
    ]
    prepared = await manager.prepare(
        messages,
        [],
        session_id="session",
        run_id="run",
        force=True,
    )

    assert prepared.snapshot is not None
    assert snapshots.commits == 1
    assert len(prepared.messages) < len(messages)


@pytest.mark.asyncio
async def test_failed_compaction_does_not_persist_an_unusable_snapshot():
    snapshots = CommitTrackingSnapshots()
    manager = ContextManager(
        snapshot_repo=snapshots,
        token_counter=TokenCounter("gpt-4o"),
        budget_planner=BudgetPlanner(context_window=8000),
        compactor=ContextCompactor(keep_recent_turns=1),
        model_id="gpt-4o",
    )
    messages = [
        HumanMessage(content="old context"),
        AIMessage(
            content=" ".join(
                f"recent-token-{index}" for index in range(12000)
            )
        ),
    ]
    with pytest.raises(ContextBudgetExceeded):
        await manager.prepare(
            messages,
            [],
            session_id="session",
            run_id="run",
            force=True,
        )
    assert snapshots.saves == 0
    assert snapshots.commits == 0


def test_large_tool_result_is_recoverable_through_bounded_reader(
    tmp_path: Path,
):
    store = ToolResultStore(tmp_path, threshold_bytes=1024, preview_chars=200)
    original = "0123456789" * 1000
    result = store.maybe_offload(
        session_id="session-1",
        run_id="run-1",
        tool_call_id="call-1",
        tool_name="run_shell",
        result=ToolResult(status="success", content={"stdout": original}),
    )
    assert isinstance(result.content, dict)
    artifact_id = result.content["artifact_id"]
    first = ReadToolResultTool(store).execute(
        {"artifact_id": artifact_id, "offset": 0, "limit": 700},
        {"session_id": "session-1"},
    )
    assert first.status == "success"
    assert first.content["complete"] is False
    pages = [first.content["content"]]
    next_offset = first.content["next_offset"]
    while True:
        page = ReadToolResultTool(store).execute(
            {
                "artifact_id": artifact_id,
                "offset": next_offset,
                "limit": 700,
            },
            {"session_id": "session-1"},
        )
        assert page.status == "success"
        pages.append(page.content["content"])
        if page.content["complete"]:
            break
        next_offset = page.content["next_offset"]
    assert "".join(pages) == store._serialize(
        content={"stdout": original},
        error=None,
        status="success",
        tool_name="run_shell",
        tool_call_id="call-1",
    )
    assert original in "".join(pages)
    artifact_path = next(
        store._session_directory("session-1").glob(f"{artifact_id}.json")
    )
    artifact_path.write_text("corrupted", encoding="utf-8")
    with pytest.raises(ValueError, match="integrity check failed"):
        store.read(
            session_id="session-1",
            artifact_id=artifact_id,
            offset=0,
            limit=100,
        )


@pytest.mark.asyncio
async def test_extraction_is_idempotent_and_removes_staging_vectors(
    tmp_path: Path,
):
    db = Database(tmp_path / "extraction.db")
    await db.initialize()
    await _seed_database(db)
    backend = FakeMemoryBackend()
    job = MemoryJob(
        id="job-1",
        workspace_id="workspace-a",
        session_id="session-a",
        run_id="run-a",
        status=MemoryJobStatus.PROCESSING,
        attempts=1,
        max_attempts=3,
        error=None,
        locked_at=datetime.utcnow(),
        created_at=datetime.utcnow(),
        updated_at=datetime.utcnow(),
    )
    try:
        async with db.get_session() as session:
            service = MemoryService(MemoryRepository(session), backend=backend)
            runtime = type(
                "Runtime",
                (),
                {"backend": backend, "service": service},
            )()
            extraction = MemoryExtractionService(
                session,
                data_dir=tmp_path,
            )
            with patch(
                "codeharness.context.extraction.build_memory_runtime",
                new=AsyncMock(return_value=runtime),
            ):
                first_count = await extraction.process(job)
                second_count = await extraction.process(job)
            memories = await MemoryRepository(session).list("workspace-a")
            await session.commit()
        assert first_count == 1
        assert second_count == 1
        assert len(memories) == 1
        assert memories[0].status is MemoryStatus.CANDIDATE
        assert "pytest" in memories[0].content
        assert backend.deleted
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_extraction_job_recovers_interrupted_attempts_and_caps_retries(
    tmp_path: Path,
):
    db = Database(tmp_path / "extraction-recovery.db")
    await db.initialize()
    await _seed_database(db)
    try:
        async with db.get_session() as session:
            jobs = MemoryJobRepository(session)
            queued = await jobs.enqueue(
                workspace_id="workspace-a",
                session_id="session-a",
                run_id="run-a",
            )
            first = await jobs.claim_next()
            assert first is not None and first.attempts == 1

            assert await jobs.recover_stale(older_than_seconds=-1) == 1
            second = await jobs.claim_next()
            assert second is not None and second.attempts == 2
            await jobs.fail(second.id, "temporary provider failure")
            awaiting_retry = await jobs.get(queued.id)
            assert awaiting_retry is not None
            assert awaiting_retry.status is MemoryJobStatus.PENDING

            third = await jobs.claim_next()
            assert third is not None and third.attempts == 3
            assert await jobs.recover_stale(older_than_seconds=-1) == 1
            exhausted = await jobs.get(queued.id)
            assert exhausted is not None
            assert exhausted.status is MemoryJobStatus.FAILED
            assert "final allowed attempt" in exhausted.error

            retried = await jobs.retry(queued.id)
            assert retried is not None
            assert retried.status is MemoryJobStatus.PENDING
            assert retried.attempts == 0
            await session.commit()
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_legacy_memory_schema_is_rebuilt_without_losing_rows(tmp_path: Path):
    path = tmp_path / "legacy.db"
    database = Database(path)
    await database.initialize()
    await database.close()

    now = datetime.utcnow().isoformat(sep=" ")
    with closing(sqlite3.connect(path)) as connection:
        connection.execute(
            "INSERT INTO workspaces "
            "(id, name, root_path, permission_mode, created_at) "
            "VALUES ('workspace-a', 'A', '/tmp/a', 'read-only', ?)",
            (now,),
        )
        connection.execute("DROP TABLE memories")
        connection.execute(
            """
            CREATE TABLE memories (
                id VARCHAR NOT NULL PRIMARY KEY,
                workspace_id VARCHAR NOT NULL,
                session_id VARCHAR,
                type VARCHAR NOT NULL,
                content TEXT NOT NULL,
                source TEXT,
                status VARCHAR NOT NULL
                    CHECK (status IN ('candidate', 'verified')),
                embedding TEXT,
                created_at DATETIME NOT NULL,
                updated_at DATETIME NOT NULL,
                UNIQUE (workspace_id, content)
            )
            """
        )
        connection.executemany(
            "INSERT INTO memories "
            "(id, workspace_id, type, content, source, status, embedding, "
            "created_at, updated_at) "
            "VALUES (?, 'workspace-a', 'semantic', ?, 'legacy', ?, NULL, ?, ?)",
            [
                ("candidate-1", "candidate", "candidate", now, now),
                ("verified-1", "verified", "verified", now, now),
            ],
        )
        connection.commit()

    database = Database(path)
    await database.initialize()
    await database.close()

    with closing(sqlite3.connect(path)) as connection:
        columns = {
            row[1] for row in connection.execute("PRAGMA table_info(memories)")
        }
        assert {
            "scope",
            "scope_id",
            "source_run_id",
            "evidence_refs",
            "backend_id",
            "embedding_fingerprint",
            "version",
        } <= columns
        rows = connection.execute(
            "SELECT id, status, scope, scope_id, evidence_refs, version "
            "FROM memories ORDER BY id"
        ).fetchall()
        assert rows == [
            (
                "candidate-1",
                "candidate",
                "project",
                "project:workspace-a",
                "[]",
                1,
            ),
            (
                "verified-1",
                "verified",
                "project",
                "project:workspace-a",
                "[]",
                1,
            ),
        ]
        connection.execute(
            "UPDATE memories "
            "SET status = 'deprecated', scope = 'user', source_run_id = 'run-a' "
            "WHERE id = 'candidate-1'"
        )
        connection.commit()

    with closing(sqlite3.connect(path)) as connection:
        with pytest.raises(sqlite3.IntegrityError):
            connection.execute(
                "INSERT INTO memories "
                "(id, workspace_id, scope, type, content, source_run_id, "
                "status, created_at, updated_at) "
                "VALUES ('duplicate', 'workspace-a', 'project', 'semantic', "
                "'candidate', 'run-a', 'candidate', ?, ?)",
                (now, now),
            )
