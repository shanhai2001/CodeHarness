"""Long- and short-term memory integration behavior."""
import sqlite3
from contextlib import closing
from datetime import datetime
from pathlib import Path
from unittest.mock import AsyncMock, patch

import pytest
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage

from codeharness.context.compaction import ContextCompactor
from codeharness.context.extraction import MemoryExtractionService
from codeharness.context.manager import ContextManager
from codeharness.context.mem0_adapter import BackendMemory
from codeharness.context.memory import MemoryService, SensitiveMemoryError
from codeharness.context.offloading import ReadToolResultTool, ToolResultStore
from codeharness.context.runtime import (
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
    PermissionMode,
    Run,
    RunStatus,
    Session,
    Workspace,
)
from codeharness.infrastructure.repositories import (
    MemoryRepository,
    RunRepository,
    SessionRepository,
    WorkspaceRepository,
)
from codeharness.workspace.tools import ToolResult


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
        is_default=False,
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
            await service.verify(preference.id, "workspace-a")
            cross_workspace_user_block = await service.context_block(
                query="answer style",
                workspace_id="workspace-b",
                session_id=None,
            )
            assert cross_workspace_user_block is not None
            assert "Prefer concise answers." in cross_workspace_user_block
            with pytest.raises(SensitiveMemoryError):
                await service.add_candidate(
                    workspace_id="workspace-a",
                    content="api_key=sk-abcdefghijklmnop",
                )
            await session.commit()
    finally:
        await db.close()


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
            "source_run_id",
            "evidence_refs",
            "backend_id",
            "embedding_fingerprint",
            "version",
        } <= columns
        rows = connection.execute(
            "SELECT id, status, scope, evidence_refs, version "
            "FROM memories ORDER BY id"
        ).fetchall()
        assert rows == [
            ("candidate-1", "candidate", "project", "[]", 1),
            ("verified-1", "verified", "project", "[]", 1),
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
