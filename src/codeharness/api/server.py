"""FastAPI service for CodeHarness."""
import asyncio
import json
import logging
import uuid
from contextlib import asynccontextmanager, suppress
from datetime import datetime
from pathlib import Path
from typing import Annotated, Literal
from urllib.parse import urlsplit

import uvicorn
from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field, field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict
from sqlalchemy.exc import IntegrityError

from codeharness import __version__
from codeharness.agent.model import ModelMessage, ModelProvider
from codeharness.agent.process import build_process_steps
from codeharness.agent.provider_service import create_runtime_provider
from codeharness.api.agent_runs import make_agent_router
from codeharness.api.mcp import load_mcp_configs, make_mcp_router
from codeharness.api.memory import make_memory_router
from codeharness.api.observability import make_observability_router
from codeharness.api.settings import make_settings_router
from codeharness.api.skills import make_skills_router
from codeharness.context.extraction import MemoryExtractionWorker
from codeharness.context.mem0_adapter import close_mem0_adapters
from codeharness.infrastructure.config import CodeHarnessConfig
from codeharness.infrastructure.credentials import LocalCredentialStore
from codeharness.infrastructure.database import Database
from codeharness.infrastructure.models import PermissionMode, Run, RunStatus, Session, Workspace
from codeharness.infrastructure.repositories import (
    ModelConfigurationRepository,
    ProviderRepository,
    RunRepository,
    SessionRepository,
    WorkspaceRepository,
)
from codeharness.infrastructure.repositories.agent_run import AgentRunRepository
from codeharness.mcp import McpRuntimeRegistry
from codeharness.observability import lifecycle as observability_lifecycle
from codeharness.planner.manager import DatabasePlanStore, snapshot_from_stored
from codeharness.workspace.filesystem import FileSystem

logger = logging.getLogger(__name__)


# Request/Response models

class CreateWorkspaceRequest(BaseModel):
    """Request to create workspace."""

    name: str = ""
    root_path: str
    permission_mode: str = "read-only"


class WorkspaceResponse(BaseModel):
    """Workspace response."""

    id: str
    name: str
    root_path: str
    permission_mode: str
    created_at: datetime


class CreateRunRequest(BaseModel):
    """Request to create run."""

    user_message: str = Field(..., min_length=1)
    session_id: str | None = None


class RunResponse(BaseModel):
    """Run response."""

    run_id: str
    session_id: str
    workspace_id: str | None
    status: str
    user_message: str
    assistant_message: str | None = None
    total_tokens: int = 0
    error: str | None = None
    created_at: datetime


class SessionResponse(BaseModel):
    """Session response."""

    id: str
    workspace_id: str | None
    title: str | None = None
    created_at: datetime


class RenameSessionRequest(BaseModel):
    title: str = Field(..., min_length=1, max_length=200)


class ArchiveSessionRequest(BaseModel):
    archived: bool


class ArchiveWorkspaceRequest(BaseModel):
    archived: bool


class ProcessStepResponse(BaseModel):
    """One visible step that preceded the final assistant answer."""

    id: str
    kind: Literal["model", "tool"]
    content: str | None = None
    tool: str | None = None
    status: Literal["running", "completed", "failed", "cancelled"]


class MessageResponse(BaseModel):
    id: str
    role: str
    content: str
    timestamp: datetime
    process_steps: list[ProcessStepResponse] = Field(default_factory=list)
    cancelled: bool = False
    plan: dict | None = None


class ServiceConfig(BaseSettings):
    """Service configuration."""

    model_config = SettingsConfigDict(
        env_prefix="CODEHARNESS_API_",
        env_nested_delimiter="__",
        case_sensitive=False,
        extra="ignore",
    )

    host: str = "127.0.0.1"
    port: int = 8888
    data_dir: str = "~/.codeharness"
    database_path: str = "~/.codeharness/app.db"
    max_concurrent_runs: int = 1
    cors_origins: Annotated[list[str], NoDecode] = Field(
        default_factory=lambda: [
            "http://127.0.0.1:5173",
            "http://localhost:5173",
        ]
    )

    @field_validator("cors_origins", mode="before")
    @classmethod
    def parse_cors_origins(cls, value):
        """Accept JSON arrays or comma-separated origins from environment variables."""
        if isinstance(value, str):
            stripped = value.strip()
            if not stripped:
                return []
            if stripped.startswith("["):
                parsed = json.loads(stripped)
                if not isinstance(parsed, list):
                    raise ValueError("CORS origins must be a JSON array or comma-separated list")
                value = parsed
            else:
                value = [item.strip() for item in stripped.split(",") if item.strip()]
        if not isinstance(value, list):
            raise ValueError("CORS origins must be a JSON array or comma-separated list")
        return [cls._validate_cors_origin(origin) for origin in value]

    @staticmethod
    def _validate_cors_origin(origin: object) -> str:
        """Validate an exact browser origin and reject wildcards or paths."""
        if not isinstance(origin, str):
            raise ValueError("CORS origins must be strings")
        candidate = origin.strip()
        if candidate == "*":
            raise ValueError("CORS origins must not use the wildcard '*'")
        parsed = urlsplit(candidate)
        if parsed.scheme not in {"http", "https"} or not parsed.netloc:
            raise ValueError(f"Invalid CORS origin: {origin!r}")
        if parsed.username or parsed.password:
            raise ValueError("CORS origins must not contain credentials")
        if parsed.path not in {"", "/"} or parsed.query or parsed.fragment:
            raise ValueError("CORS origins must contain only scheme, host, and optional port")
        return f"{parsed.scheme}://{parsed.netloc}"


# Global state
service_config: ServiceConfig | None = None
database: Database | None = None
model_provider: ModelProvider | None = None
app_config: object | None = None
memory_worker_task: asyncio.Task | None = None
mcp_registry = McpRuntimeRegistry(
    lambda workspace_id: load_mcp_configs(database, workspace_id)
)


def configured_data_dir() -> Path:
    """Return the local data directory without loading legacy model settings."""
    config = service_config or ServiceConfig()
    return Path(config.data_dir).expanduser()


async def default_database_model():
    """Resolve the default runtime model exclusively from database configuration."""
    if not database:
        raise HTTPException(status_code=500, detail="Database not initialized")
    async with database.get_session() as session:
        model = await ModelConfigurationRepository(session).get_default()
        provider = (
            await ProviderRepository(session).get(model.provider_id)
            if model is not None
            else None
        )
    if model is None or provider is None or not provider.enabled:
        return None
    stored = LocalCredentialStore(configured_data_dir()).get(provider.id)
    if provider.auth_type == "bearer" and not stored["api_key"]:
        raise HTTPException(
            status_code=400,
            detail=f"{provider.name} 尚未配置 API Key",
        )
    provider_runtime = create_runtime_provider(
        provider,
        stored["api_key"],
        stored["headers"],
        model.model_id,
    )
    return provider_runtime, model


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Lifespan context manager for startup/shutdown."""
    global database, model_provider, app_config, memory_worker_task

    config = service_config or ServiceConfig()
    db_path = Path(config.database_path).expanduser()
    db_path.parent.mkdir(parents=True, exist_ok=True)
    database = Database(db_path)
    await database.initialize()
    observability_config = CodeHarnessConfig().observability
    observability_lifecycle.mount_embedded(
        app,
        observability_config,
        configured_data_dir(),
    )
    await asyncio.to_thread(
        observability_lifecycle.start,
        observability_config,
        configured_data_dir(),
    )
    # Web model execution is configured exclusively from model_providers and
    # configured_models. Environment-backed model settings are intentionally ignored.
    model_provider = None
    app_config = None
    memory_worker = MemoryExtractionWorker(
        session_factory=database.session_factory,
        data_dir=configured_data_dir(),
    )
    memory_worker_task = asyncio.create_task(memory_worker.run())

    try:
        yield
    finally:
        memory_worker.stop()
        if memory_worker_task is not None:
            memory_worker_task.cancel()
            with suppress(asyncio.CancelledError):
                await memory_worker_task
        memory_worker_task = None
        await asyncio.to_thread(observability_lifecycle.stop)
        await mcp_registry.close_all()
        await close_mem0_adapters()
        await database.close()
        database = None
        model_provider = None
        app_config = None


app = FastAPI(
    title="CodeHarness API",
    description="AI-powered coding agent with multi-turn conversations",
    version=__version__,
    lifespan=lifespan,
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=ServiceConfig().cors_origins,
    allow_credentials=False,
    allow_methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Content-Type", "Authorization"],
    max_age=600,
)

app.include_router(make_agent_router(lambda: database, configured_data_dir, mcp_registry))
app.include_router(make_settings_router(lambda: database, configured_data_dir))
app.include_router(make_memory_router(lambda: database, configured_data_dir))
app.include_router(make_skills_router(lambda: database, configured_data_dir))
app.include_router(make_mcp_router(lambda: database, configured_data_dir, mcp_registry))
app.include_router(
    make_observability_router(
        configured_data_dir,
        lambda: CodeHarnessConfig().observability,
    )
)


# Workspace endpoints

@app.post("/api/workspaces", response_model=WorkspaceResponse)
async def create_workspace(request: CreateWorkspaceRequest):
    """Create a new workspace."""
    if not database:
        raise HTTPException(status_code=500, detail="Database not initialized")

    root = Path(request.root_path).expanduser()
    if not root.is_absolute():
        raise HTTPException(status_code=400, detail="Workspace path must be absolute")
    try:
        root_path = str(FileSystem(root).root_path)
    except (ValueError, OSError) as error:
        raise HTTPException(status_code=400, detail=str(error)) from error

    async with database.get_session() as db_session:
        workspace_repo = WorkspaceRepository(db_session)

        # Generate workspace ID
        import uuid
        workspace_id = str(uuid.uuid4())

        # Parse permission mode
        try:
            permission_mode = PermissionMode(request.permission_mode)
        except ValueError:
            raise HTTPException(status_code=400, detail=f"Invalid permission mode: {request.permission_mode}")

        # Create workspace
        workspace = Workspace(
            id=workspace_id,
            name=request.name.strip() or Path(root_path).name or root_path,
            root_path=root_path,
            permission_mode=permission_mode,
            created_at=datetime.now(),
        )

        try:
            await workspace_repo.create(workspace)
            await db_session.commit()
        except IntegrityError as error:
            await db_session.rollback()
            raise HTTPException(status_code=409, detail="Workspace path already exists") from error

        return WorkspaceResponse(
            id=workspace.id,
            name=workspace.name,
            root_path=workspace.root_path,
            permission_mode=workspace.permission_mode.value,
            created_at=workspace.created_at,
        )


@app.get("/api/workspaces", response_model=list[WorkspaceResponse])
async def list_workspaces():
    """List all workspaces."""
    if not database:
        raise HTTPException(status_code=500, detail="Database not initialized")

    async with database.get_session() as db_session:
        workspace_repo = WorkspaceRepository(db_session)
        workspaces = await workspace_repo.list(include_archived=False)

        return [
            WorkspaceResponse(
                id=w.id,
                name=w.name,
                root_path=w.root_path,
                permission_mode=w.permission_mode.value,
                created_at=w.created_at,
            )
            for w in workspaces
        ]


@app.get("/api/workspaces/archived", response_model=list[WorkspaceResponse])
async def archived_workspaces():
    """List archived workspaces."""
    if not database:
        raise HTTPException(status_code=500, detail="Database not initialized")

    async with database.get_session() as db_session:
        workspaces = await WorkspaceRepository(db_session).list(include_archived=True)
        return [
            WorkspaceResponse(
                id=w.id,
                name=w.name,
                root_path=w.root_path,
                permission_mode=w.permission_mode.value,
                created_at=w.created_at,
            )
            for w in workspaces
            if w.archived_at is not None
        ]


@app.get("/api/workspaces/{workspace_id}", response_model=WorkspaceResponse)
async def get_workspace(workspace_id: str):
    """Get workspace by ID."""
    if not database:
        raise HTTPException(status_code=500, detail="Database not initialized")

    async with database.get_session() as db_session:
        workspace_repo = WorkspaceRepository(db_session)
        workspace = await workspace_repo.get(workspace_id)

        if not workspace:
            raise HTTPException(status_code=404, detail="Workspace not found")

        return WorkspaceResponse(
            id=workspace.id,
            name=workspace.name,
            root_path=workspace.root_path,
            permission_mode=workspace.permission_mode.value,
            created_at=workspace.created_at,
        )


@app.patch("/api/workspaces/{workspace_id}/archive", status_code=204)
async def set_workspace_archive(workspace_id: str, request: ArchiveWorkspaceRequest):
    """Archive or restore a workspace without deleting its files or history."""
    if not database:
        raise HTTPException(status_code=500, detail="Database not initialized")
    async with database.get_session() as db_session:
        if not await WorkspaceRepository(db_session).set_archived(workspace_id, request.archived):
            raise HTTPException(status_code=404, detail="Workspace not found")
        await db_session.commit()


# Session endpoints

@app.get("/api/sessions/archived", response_model=list[SessionResponse])
async def archived_sessions():
    if not database:
        raise HTTPException(status_code=500, detail="Database not initialized")
    async with database.get_session() as db_session:
        sessions = await SessionRepository(db_session).list_archived()
        return [SessionResponse(id=item.id, workspace_id=item.workspace_id, title=item.title, created_at=item.created_at) for item in sessions]


@app.patch("/api/workspaces/{workspace_id}/sessions/{session_id}/archive", status_code=204)
async def set_session_archive(workspace_id: str, session_id: str, request: ArchiveSessionRequest):
    workspace_id = None if workspace_id == "-" else workspace_id
    if not database:
        raise HTTPException(status_code=500, detail="Database not initialized")
    async with database.get_session() as db_session:
        if not await SessionRepository(db_session).set_archived(workspace_id, session_id, request.archived):
            raise HTTPException(status_code=404, detail="Session not found")
        await db_session.commit()

@app.get("/api/sessions/recent", response_model=list[SessionResponse])
async def recent_sessions(limit: Annotated[int | None, Query(ge=1)] = None):
    if not database:
        raise HTTPException(status_code=500, detail="Database not initialized")
    async with database.get_session() as db_session:
        sessions = await SessionRepository(db_session).list_recent(limit=limit)
        return [SessionResponse(id=item.id, workspace_id=item.workspace_id, title=item.title, created_at=item.created_at) for item in sessions]

@app.patch("/api/workspaces/{workspace_id}/sessions/{session_id}", response_model=SessionResponse)
async def rename_session(workspace_id: str, session_id: str, request: RenameSessionRequest):
    workspace_id = None if workspace_id == "-" else workspace_id
    if not database:
        raise HTTPException(status_code=500, detail="Database not initialized")
    title = request.title.strip()
    if not title:
        raise HTTPException(status_code=422, detail="Title must not be empty")
    async with database.get_session() as db_session:
        repo = SessionRepository(db_session)
        if not await repo.rename(workspace_id, session_id, title):
            raise HTTPException(status_code=404, detail="Session not found")
        session = await repo.get(session_id)
        await db_session.commit()
        return SessionResponse(id=session.id, workspace_id=session.workspace_id, title=session.title, created_at=session.created_at)

@app.get("/api/sessions/search", response_model=list[SessionResponse])
async def search_sessions(q: str = Query(..., min_length=1, max_length=200)):
    if not database:
        raise HTTPException(status_code=500, detail="Database not initialized")
    query = q.strip()
    if not query:
        return []
    async with database.get_session() as db_session:
        sessions = await SessionRepository(db_session).search(query)
        return [SessionResponse(id=item.id, workspace_id=item.workspace_id, title=item.title, created_at=item.created_at) for item in sessions]

@app.get("/api/workspaces/{workspace_id}/sessions", response_model=list[SessionResponse])
async def list_sessions(workspace_id: str, limit: int = 10):
    """List sessions in workspace."""
    if not database:
        raise HTTPException(status_code=500, detail="Database not initialized")

    async with database.get_session() as db_session:
        session_repo = SessionRepository(db_session)
        sessions = await session_repo.list(workspace_id, limit=limit)

        return [
            SessionResponse(
                id=s.id,
                workspace_id=s.workspace_id,
                title=s.title,
                created_at=s.created_at,
            )
            for s in sessions
        ]


# Run endpoints

@app.get("/api/workspaces/{workspace_id}/sessions/{session_id}/messages", response_model=list[MessageResponse])
async def list_session_messages(workspace_id: str, session_id: str):
    workspace_id = None if workspace_id == "-" else workspace_id
    if not database:
        raise HTTPException(status_code=500, detail="Database not initialized")

    async with database.get_session() as db_session:
        session = await SessionRepository(db_session).get(session_id)
        if not session or session.workspace_id != workspace_id:
            raise HTTPException(status_code=404, detail="Session not found")

        runs = await RunRepository(db_session).list_by_session(session_id)
        events = await AgentRunRepository(db_session).events_for_runs([run.id for run in runs])
        try:
            plans = await DatabasePlanStore(database).load_many([run.id for run in runs])
        except Exception:
            # Plan display is additive; conversation history must still load if
            # the optional planner store is unavailable or inconsistent.
            logger.warning("Failed to load plans for session %s", session_id)
            plans = {}
        messages = []
        for run in reversed(runs):
            if run.user_message:
                messages.append(MessageResponse(id=f"{run.id}-user", role="user", content=run.user_message, timestamp=run.created_at))
            cancelled = run.status == RunStatus.CANCELLED
            process_steps = build_process_steps(
                events.get(run.id, []),
                run.result,
                cancelled=cancelled,
            )
            has_plan = run.id in plans
            if run.result or (cancelled and process_steps) or has_plan:
                messages.append(
                    MessageResponse(
                        id=f"{run.id}-assistant",
                        role="assistant",
                        content=run.result or "",
                        timestamp=run.updated_at,
                        process_steps=process_steps,
                        cancelled=cancelled,
                        plan=(
                            snapshot_from_stored(plans[run.id]).model_dump(mode="json")
                            if run.id in plans
                            else None
                        ),
                    )
                )
        return messages


@app.post("/api/workspaces/{workspace_id}/runs", response_model=RunResponse)
async def create_run(workspace_id: str, request: CreateRunRequest):
    workspace_id = None if workspace_id == "-" else workspace_id
    """Create and execute a new run synchronously."""
    if not database:
        raise HTTPException(status_code=500, detail="Database not initialized")

    async with database.get_session() as db_session:
        workspace_repo = WorkspaceRepository(db_session)
        session_repo = SessionRepository(db_session)
        run_repo = RunRepository(db_session)

        # Verify workspace exists first (before checking provider)
        if workspace_id is not None:
            workspace = await workspace_repo.get(workspace_id)
            if not workspace:
                raise HTTPException(status_code=404, detail="Workspace not found")

        # Resolve execution from the current database-backed model configuration.
        binding = (
            await default_database_model()
            if model_provider is None and isinstance(database, Database)
            else None
        )
        if binding is not None:
            runtime_provider, configured_model = binding
            selected_model = configured_model.model_id
            provider_config_id = configured_model.id
            permission_mode = (
                workspace.permission_mode
                if workspace_id is not None and workspace is not None
                else PermissionMode.READ_ONLY
            )
        elif model_provider is not None:
            # Compatibility for isolated tests that inject a runtime provider.
            # Production startup never populates this fallback from environment data.
            runtime_provider = model_provider
            selected_model = getattr(model_provider, "model", None)
            provider_config_id = None
            permission_mode = PermissionMode.READ_ONLY
        else:
            raise HTTPException(
                status_code=503,
                detail="请先在设置中添加并启用供应商和模型",
            )

        # Handle session - either use existing or create new
        session: Session
        if request.session_id:
            # Verify session exists and belongs to workspace
            existing_session = await session_repo.get(request.session_id)
            if not existing_session:
                raise HTTPException(status_code=404, detail="Session not found")
            if existing_session.workspace_id != workspace_id:
                raise HTTPException(status_code=403, detail="Session does not belong to this workspace")
            session = existing_session
        else:
            # Create new session with auto-generated title from first message
            session_id = str(uuid.uuid4())
            now = datetime.utcnow()

            # Generate title from user message (first 50 chars, or up to first newline)
            title = request.user_message.split('\n')[0][:50].strip()
            if len(request.user_message.split('\n')[0]) > 50:
                title += '...'

            session = Session(
                id=session_id,
                workspace_id=workspace_id,
                agent_id="default",
                thread_id=str(uuid.uuid4()),
                title=title,
                created_at=now,
                updated_at=now,
            )
            await session_repo.create(session)
            await db_session.flush()

        # Create run record BEFORE calling model (required for no-blind-retry safety)
        run_id = str(uuid.uuid4())
        now = datetime.utcnow()
        run = Run(
            id=run_id,
            session_id=session.id,
            status=RunStatus.RUNNING,
            user_message=request.user_message,
            result=None,
            error=None,
            usage_total_tokens=None,
            created_at=now,
            updated_at=now,
        )
        await run_repo.create(run)
        await AgentRunRepository(db_session).create(
            run_id,
            permission_mode,
            selected_model,
            None,
            False,
            provider_config_id,
        )
        await db_session.commit()  # Commit before model call

        # Now call the model
        try:
            # Build conversation history from previous runs
            previous_runs = await run_repo.list_by_session(session.id, exclude_run_id=run_id)
            messages: list[ModelMessage] = []

            # Add history in chronological order (list_by_session returns desc, so reverse)
            for prev_run in reversed(previous_runs):
                if prev_run.user_message:
                    messages.append(ModelMessage(role="user", content=prev_run.user_message))
                if prev_run.result:
                    messages.append(ModelMessage(role="assistant", content=prev_run.result))

            # Add current user message
            messages.append(ModelMessage(role="user", content=request.user_message))

            # Call model
            response = await runtime_provider.generate(
                messages=messages,
                tools=None,  # No tools in this initial chain
            )

            # Update run with result
            assistant_message = response.content or ""
            total_tokens = response.usage.total_tokens if response.usage else 0

            await run_repo.update_result(
                run_id=run_id,
                status=RunStatus.COMPLETED,
                result=assistant_message,
                total_tokens=total_tokens,
            )

            # Update session timestamp
            await session_repo.update_timestamp(session.id)
            await db_session.commit()

            return RunResponse(
                run_id=run_id,
                session_id=session.id,
                workspace_id=workspace_id,
                status=RunStatus.COMPLETED.value,
                user_message=request.user_message,
                assistant_message=assistant_message,
                total_tokens=total_tokens,
                created_at=run.created_at,
            )

        except Exception as e:
            # Model call or processing failed
            # Update run to FAILED status with safe error message
            error_message = "模型调用失败，请稍后重试"
            logger.error(f"Model call failed for run {run_id}")

            await run_repo.update_result(
                run_id=run_id,
                status=RunStatus.FAILED,
                error=error_message,
            )
            await db_session.commit()

            # Return error response (don't raise exception, return structured error)
            return RunResponse(
                run_id=run_id,
                session_id=session.id,
                workspace_id=workspace_id,
                status=RunStatus.FAILED.value,
                user_message=request.user_message,
                assistant_message=None,
                total_tokens=0,
                error=error_message,
                created_at=run.created_at,
            )


@app.get("/api/workspaces/{workspace_id}/runs/{run_id}", response_model=RunResponse)
async def get_run(workspace_id: str, run_id: str):
    workspace_id = None if workspace_id == "-" else workspace_id
    """Get run status."""
    if not database:
        raise HTTPException(status_code=500, detail="Database not initialized")

    async with database.get_session() as db_session:
        run_repo = RunRepository(db_session)
        run = await run_repo.get(run_id)

        if not run:
            raise HTTPException(status_code=404, detail="Run not found")

        # Verify workspace ownership through Session
        session_repo = SessionRepository(db_session)
        session = await session_repo.get(run.session_id)

        if not session or session.workspace_id != workspace_id:
            raise HTTPException(status_code=404, detail="Run not found")

        return RunResponse(
            run_id=run.id,
            session_id=run.session_id,
            workspace_id=session.workspace_id,
            status=run.status.value,
            user_message=run.user_message or "",
            assistant_message=run.result,
            total_tokens=run.usage_total_tokens or 0,
            error=run.error,
            created_at=run.created_at,
        )


@app.post("/api/workspaces/{workspace_id}/runs/{run_id}/cancel")
async def cancel_run(workspace_id: str, run_id: str):
    workspace_id = None if workspace_id == "-" else workspace_id
    """Cancel a running request."""
    if not database:
        raise HTTPException(status_code=500, detail="Database not initialized")

    async with database.get_session() as db_session:
        run_repo = RunRepository(db_session)
        session_repo = SessionRepository(db_session)

        # Get run
        run = await run_repo.get(run_id)
        if not run:
            raise HTTPException(status_code=404, detail="Run not found")

        # Verify workspace ownership
        session = await session_repo.get(run.session_id)
        if not session or session.workspace_id != workspace_id:
            raise HTTPException(status_code=404, detail="Run not found")

        # Check if run is cancellable
        if run.status not in [RunStatus.RUNNING, RunStatus.CREATED, RunStatus.WAITING_USER]:
            raise HTTPException(
                status_code=400,
                detail=f"Cannot cancel run in {run.status.value} status"
            )

        # Update status to CANCELLED
        await run_repo.update_result(
            run_id=run_id,
            status=RunStatus.CANCELLED,
            error="Cancelled by user",
        )
        await db_session.commit()

        return {
            "run_id": run_id,
            "status": "CANCELLED",
            "message": "Run cancelled successfully"
        }


# Filesystem browsing endpoints

@app.get("/api/filesystem/locations")
async def get_common_locations():
    """Get common accessible directories."""
    import os
    import platform

    locations = []
    home = Path.home()

    # Always add home directory if accessible
    if home.exists() and os.access(home, os.R_OK):
        locations.append({
            "name": "Home",
            "path": str(home),
        })

    # Common subdirectories
    common_dirs = ["Desktop", "Documents", "Downloads", "Projects"]
    for dir_name in common_dirs:
        dir_path = home / dir_name
        if dir_path.exists() and dir_path.is_dir() and os.access(dir_path, os.R_OK):
            locations.append({
                "name": dir_name,
                "path": str(dir_path),
            })

    # Root directory (platform-specific)
    if platform.system() == "Windows":
        # Add drive letters on Windows
        for drive in ["C:\\", "D:\\", "E:\\"]:
            drive_path = Path(drive)
            if drive_path.exists() and os.access(drive_path, os.R_OK):
                locations.append({
                    "name": drive,
                    "path": drive,
                })
    else:
        # Unix-like: add root
        root = Path("/")
        if os.access(root, os.R_OK):
            locations.append({
                "name": "Root",
                "path": "/",
            })

    return {"locations": locations}


@app.get("/api/filesystem/directories")
async def get_directories(path: str = Query(..., description="Directory path to browse")):
    """Get subdirectories of specified path."""
    import os

    try:
        # Normalize path
        if path.startswith("~"):
            path = str(Path(path).expanduser())

        target_path = Path(path).resolve()

        # Verify path exists and is a directory
        if not target_path.exists():
            raise HTTPException(status_code=404, detail="Path does not exist")

        if not target_path.is_dir():
            raise HTTPException(status_code=400, detail="Path is not a directory")

        # Check read permission
        if not os.access(target_path, os.R_OK):
            raise HTTPException(status_code=403, detail="Permission denied")

        # Get parent directory
        parent = str(target_path.parent) if target_path.parent != target_path else None

        # List subdirectories
        directories = []
        try:
            for entry in sorted(target_path.iterdir()):
                # Skip hidden files/dirs by default
                if entry.name.startswith("."):
                    continue

                # Only include directories
                if entry.is_dir():
                    # Check if we have read access
                    if os.access(entry, os.R_OK):
                        directories.append({
                            "name": entry.name,
                            "path": str(entry),
                        })
        except PermissionError:
            # Can list directory but can't read some entries
            pass

        return {
            "path": str(target_path),
            "parent": parent,
            "directories": directories,
        }

    except HTTPException:
        # Re-raise HTTP exceptions
        raise
    except PermissionError:
        raise HTTPException(status_code=403, detail="Permission denied")
    except Exception as e:
        logger.error(f"Error browsing directory {path}: {e}")
        raise HTTPException(status_code=500, detail="Failed to browse directory")


# Health endpoint

@app.get("/health")
async def health_check():
    """Health check endpoint."""
    return {
        "status": "healthy",
        "version": __version__,
        "database": "connected" if database else "not connected",
    }


def start_server(config: ServiceConfig | None = None):
    """
    Start FastAPI server.

    Args:
        config: Service configuration
    """
    global service_config
    service_config = config or ServiceConfig()

    uvicorn.run(
        app,
        host=service_config.host,
        port=service_config.port,
        log_level="info",
    )


if __name__ == "__main__":
    start_server()
