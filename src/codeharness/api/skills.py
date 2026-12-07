"""Local Agent Skills discovery, management and import API."""
import asyncio
from collections.abc import Callable
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field

from codeharness.infrastructure.repositories import WorkspaceRepository
from codeharness.skills.importer import SkillImporter
from codeharness.skills.models import InvocationPolicy, SkillRecord, SkillScope
from codeharness.skills.service import SkillError, SkillManager, SkillService


class SkillSummary(BaseModel):
    id: str
    name: str
    description: str
    scope: Literal["global", "project"]
    workspace_id: str | None
    directory: str
    source_root: str
    policy: Literal["auto", "manual", "disabled"]
    configured_policy: Literal["auto", "manual", "disabled"]
    trusted: bool
    managed: bool
    effective: bool
    status: Literal["available", "untrusted", "disabled", "shadowed", "invalid"]
    status_reason: str | None = None
    version: str | None = None
    license: str | None = None
    compatibility: str | None = None
    metadata: dict[str, str] = Field(default_factory=dict)
    issues: list[str] = Field(default_factory=list)
    shadowed_by_id: str | None = None


class SkillDetail(SkillSummary):
    content: str
    frontmatter: dict
    allowed_tools: list[str]
    resources: list[str]
    content_hash: str
    directory_hash: str


class SkillListResponse(BaseModel):
    items: list[SkillSummary]
    total: int
    available: int


class SkillUpdate(BaseModel):
    policy: Literal["auto", "manual", "disabled"] | None = None
    trusted: bool | None = None


class DiscoverSkillsRequest(BaseModel):
    source_dir: str = Field(min_length=1, max_length=4096)
    workspace_id: str | None = None


class ImportSkillsRequest(BaseModel):
    candidate_ids: list[str] = Field(min_length=1, max_length=100)
    scope: Literal["global", "project"] = "global"
    workspace_id: str | None = None
    overwrite: bool = False


def _status(record: SkillRecord) -> tuple[str, str | None]:
    if record.error:
        return "invalid", record.error
    if not record.effective:
        return "shadowed", record.shadowed_reason
    if record.policy is InvocationPolicy.DISABLED:
        return "disabled", "已禁用"
    if not record.trusted:
        return "untrusted", "尚未确认信任"
    return "available", None


def _summary(record: SkillRecord) -> SkillSummary:
    status, reason = _status(record)
    return SkillSummary(
        id=record.id,
        name=record.name,
        description=record.description,
        scope=record.scope.value,
        workspace_id=record.workspace_id,
        directory=str(record.directory),
        source_root=str(record.source_root),
        policy=record.policy.value,
        configured_policy=record.configured_policy.value,
        trusted=record.trusted,
        managed=record.managed,
        effective=record.effective,
        status=status,
        status_reason=reason,
        version=record.version,
        license=record.license,
        compatibility=record.compatibility,
        metadata=record.metadata,
        issues=list(record.issues),
        shadowed_by_id=record.shadowed_by_id,
    )


def _detail(record: SkillRecord) -> SkillDetail:
    return SkillDetail(
        **_summary(record).model_dump(),
        content=record.content,
        frontmatter=record.frontmatter,
        allowed_tools=list(record.allowed_tools),
        resources=list(record.resources),
        content_hash=record.content_hash,
        directory_hash=record.directory_hash,
    )


def make_skills_router(
    get_database: Callable,
    get_data_dir: Callable = lambda: Path.home() / ".codeharness",
) -> APIRouter:
    router = APIRouter(prefix="/api/skills")
    manager: SkillManager | None = None
    importer: SkillImporter | None = None
    manager_dir: Path | None = None

    def skill_manager() -> SkillManager:
        nonlocal manager, importer, manager_dir
        selected_dir = Path(get_data_dir()).expanduser().resolve()
        if manager is None or manager_dir != selected_dir:
            manager = SkillManager(selected_dir)
            importer = SkillImporter(manager)
            manager_dir = selected_dir
        return manager

    def skill_importer() -> SkillImporter:
        skill_manager()
        assert importer is not None
        return importer

    def database():
        value = get_database()
        if value is None:
            raise HTTPException(status_code=503, detail="数据库尚未初始化")
        return value

    async def workspace_context(
        workspace_id: str | None,
    ) -> tuple[str | None, Path | None]:
        if workspace_id in (None, "", "-"):
            return None, None
        async with database().get_session() as session:
            workspace = await WorkspaceRepository(session).get(workspace_id)
        if workspace is None:
            raise HTTPException(status_code=404, detail="工作空间不存在")
        return workspace.id, Path(workspace.root_path)

    async def service_for(workspace_id: str | None) -> SkillService:
        selected_id, root = await workspace_context(workspace_id)
        return skill_manager().service(selected_id, root)

    @router.get("", response_model=SkillListResponse)
    async def list_skills(
        workspace_id: str | None = Query(default=None),
        q: str | None = Query(default=None, max_length=200),
        scope: Literal["global", "project"] | None = Query(default=None),
        available_only: bool = Query(default=False),
    ):
        service = await service_for(workspace_id)
        records = await asyncio.to_thread(
            service.list_skills,
            query=q,
            scope=SkillScope(scope) if scope else None,
            available_only=available_only,
        )
        items = [_summary(record) for record in records]
        return SkillListResponse(
            items=items,
            total=len(items),
            available=sum(1 for item in items if item.status == "available"),
        )

    @router.post("/discover")
    async def discover_skills(request: DiscoverSkillsRequest):
        workspace_id, root = await workspace_context(request.workspace_id)
        try:
            candidates = await asyncio.to_thread(
                skill_importer().discover,
                Path(request.source_dir),
                workspace_id=workspace_id,
                workspace_path=root,
            )
        except (OSError, ValueError) as error:
            raise HTTPException(status_code=400, detail=str(error)) from error
        return {
            "source_dir": request.source_dir,
            "candidates": [
                {
                    "candidate_id": candidate.candidate_id,
                    "source_directory": str(candidate.source_directory),
                    "name": candidate.name,
                    "description": candidate.description,
                    "writable": candidate.error is None,
                    "error": candidate.error,
                }
                for candidate in candidates
            ],
        }

    @router.post("/import")
    async def import_skills(request: ImportSkillsRequest):
        workspace_id, root = await workspace_context(request.workspace_id)
        try:
            results = await asyncio.to_thread(
                skill_importer().import_selected,
                candidate_ids=request.candidate_ids,
                scope=SkillScope(request.scope),
                workspace_id=workspace_id,
                workspace_path=root,
                overwrite=request.overwrite,
            )
        except (OSError, ValueError) as error:
            raise HTTPException(status_code=400, detail=str(error)) from error
        return {
            "results": [
                {
                    "name": result.name,
                    "status": result.status,
                    "skill_id": result.skill_id,
                    "message": result.message,
                }
                for result in results
            ]
        }

    @router.post("/refresh", response_model=SkillListResponse)
    async def refresh_skills(workspace_id: str | None = Query(default=None)):
        service = await service_for(workspace_id)
        records = await asyncio.to_thread(service.list_skills, refresh=True)
        items = [_summary(record) for record in records]
        return SkillListResponse(
            items=items,
            total=len(items),
            available=sum(1 for item in items if item.status == "available"),
        )

    @router.get("/{skill_id}", response_model=SkillDetail)
    async def get_skill(skill_id: str, workspace_id: str | None = Query(default=None)):
        service = await service_for(workspace_id)
        try:
            record = await asyncio.to_thread(service.get, skill_id)
        except SkillError as error:
            raise HTTPException(status_code=404, detail=str(error)) from error
        return _detail(record)

    @router.patch("/{skill_id}", response_model=SkillDetail)
    async def update_skill(
        skill_id: str,
        request: SkillUpdate,
        workspace_id: str | None = Query(default=None),
    ):
        service = await service_for(workspace_id)
        try:
            if request.policy is not None:
                await asyncio.to_thread(
                    service.set_policy,
                    skill_id,
                    InvocationPolicy(request.policy),
                )
            if request.trusted is not None:
                await asyncio.to_thread(service.set_trust, skill_id, request.trusted)
            record = await asyncio.to_thread(service.get, skill_id)
        except SkillError as error:
            raise HTTPException(status_code=400, detail=str(error)) from error
        return _detail(record)

    @router.delete("/{skill_id}", status_code=204)
    async def remove_skill(skill_id: str, workspace_id: str | None = Query(default=None)):
        selected_id, root = await workspace_context(workspace_id)
        try:
            await asyncio.to_thread(
                skill_importer().remove,
                skill_id,
                workspace_id=selected_id,
                workspace_path=root,
            )
        except SkillError as error:
            raise HTTPException(status_code=404, detail=str(error)) from error
        except (OSError, ValueError) as error:
            raise HTTPException(status_code=400, detail=str(error)) from error

    @router.get("/{skill_id}/files")
    async def list_skill_files(
        skill_id: str,
        workspace_id: str | None = Query(default=None),
    ):
        service = await service_for(workspace_id)
        try:
            record = await asyncio.to_thread(service.get, skill_id)
        except SkillError as error:
            raise HTTPException(status_code=404, detail=str(error)) from error
        return {"files": list(record.resources)}

    @router.get("/{skill_id}/file")
    async def read_skill_file(
        skill_id: str,
        path: str = Query(..., min_length=1, max_length=1024),
        workspace_id: str | None = Query(default=None),
    ):
        service = await service_for(workspace_id)
        try:
            resource = await asyncio.to_thread(
                service.read_resource_for_id,
                skill_id,
                path,
            )
        except SkillError as error:
            raise HTTPException(status_code=400, detail=str(error)) from error
        except (OSError, ValueError) as error:
            raise HTTPException(status_code=400, detail=str(error)) from error
        return resource

    return router
