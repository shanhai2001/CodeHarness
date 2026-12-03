"""FastAPI service for CodeHarness."""
from contextlib import asynccontextmanager
from datetime import datetime
from pathlib import Path
from typing import AsyncIterator

from fastapi import FastAPI, HTTPException, BackgroundTasks
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
import uvicorn

from codeharness.agent.service_v2 import AgentServiceV2, RunRequest
from codeharness.infrastructure.database import Database
from codeharness.infrastructure.models import PermissionMode, RunStatus, Workspace
from codeharness.infrastructure.repositories import (
    RunRepository,
    SessionRepository,
    WorkspaceRepository,
)


# Request/Response models

class CreateWorkspaceRequest(BaseModel):
    """Request to create workspace."""

    name: str = Field(..., min_length=1)
    root_path: str
    permission_mode: str = "workspace-write"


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
    workspace_id: str
    status: str
    user_message: str
    assistant_message: str | None = None
    total_tokens: int = 0
    error: str | None = None
    created_at: datetime


class SessionResponse(BaseModel):
    """Session response."""

    id: str
    workspace_id: str
    title: str | None = None
    created_at: datetime


class ServiceConfig(BaseModel):
    """Service configuration."""

    host: str = "127.0.0.1"
    port: int = 8080
    database_path: str = "~/.codeharness/app.db"
    max_concurrent_runs: int = 1


# Global state
service_config: ServiceConfig | None = None
database: Database | None = None
agent_service: AgentServiceV2 | None = None


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Lifespan context manager for startup/shutdown."""
    global database, agent_service

    # Startup
    if service_config:
        db_path = Path(service_config.database_path).expanduser()
        db_path.parent.mkdir(parents=True, exist_ok=True)

        database = Database(db_path)
        await database.initialize()

        # Initialize agent service (will be configured per-workspace)
        # For now, just create the database connection

    yield

    # Shutdown
    if database:
        await database.close()


app = FastAPI(
    title="CodeHarness API",
    description="AI-powered coding agent with multi-turn conversations",
    version="0.4.0",
    lifespan=lifespan,
)


# Workspace endpoints

@app.post("/api/workspaces", response_model=WorkspaceResponse)
async def create_workspace(request: CreateWorkspaceRequest):
    """Create a new workspace."""
    if not database:
        raise HTTPException(status_code=500, detail="Database not initialized")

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
            name=request.name,
            root_path=request.root_path,
            permission_mode=permission_mode,
            created_at=datetime.now(),
        )

        await workspace_repo.create(workspace)
        await db_session.commit()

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
        workspaces = await workspace_repo.list_all()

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


# Session endpoints

@app.get("/api/workspaces/{workspace_id}/sessions", response_model=list[SessionResponse])
async def list_sessions(workspace_id: str, limit: int = 10):
    """List sessions in workspace."""
    if not database:
        raise HTTPException(status_code=500, detail="Database not initialized")

    async with database.get_session() as db_session:
        session_repo = SessionRepository(db_session)
        sessions = await session_repo.list_by_workspace(workspace_id, limit=limit)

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

@app.post("/api/workspaces/{workspace_id}/runs", response_model=RunResponse)
async def create_run(workspace_id: str, request: CreateRunRequest, background_tasks: BackgroundTasks):
    """Create and execute a new run."""
    if not database:
        raise HTTPException(status_code=500, detail="Database not initialized")

    async with database.get_session() as db_session:
        # Verify workspace exists
        workspace_repo = WorkspaceRepository(db_session)
        workspace = await workspace_repo.get(workspace_id)

        if not workspace:
            raise HTTPException(status_code=404, detail="Workspace not found")

        # For now, return a placeholder
        # Full implementation would execute the agent
        import uuid
        run_id = str(uuid.uuid4())
        session_id = request.session_id or str(uuid.uuid4())

        return RunResponse(
            run_id=run_id,
            session_id=session_id,
            workspace_id=workspace_id,
            status="queued",
            user_message=request.user_message,
            created_at=datetime.now(),
        )


@app.get("/api/workspaces/{workspace_id}/runs/{run_id}", response_model=RunResponse)
async def get_run(workspace_id: str, run_id: str):
    """Get run status."""
    if not database:
        raise HTTPException(status_code=500, detail="Database not initialized")

    async with database.get_session() as db_session:
        run_repo = RunRepository(db_session)
        run = await run_repo.get(run_id)

        if not run or run.workspace_id != workspace_id:
            raise HTTPException(status_code=404, detail="Run not found")

        return RunResponse(
            run_id=run.id,
            session_id=run.session_id,
            workspace_id=run.workspace_id,
            status=run.status.value,
            user_message=run.user_message or "",
            assistant_message=run.assistant_message,
            total_tokens=run.total_tokens,
            error=run.error,
            created_at=run.created_at,
        )


# Health endpoint

@app.get("/health")
async def health_check():
    """Health check endpoint."""
    return {
        "status": "healthy",
        "version": "0.4.0",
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
