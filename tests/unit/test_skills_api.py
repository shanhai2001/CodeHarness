"""API tests for local Agent Skills discovery and management."""
from contextlib import asynccontextmanager
from datetime import datetime
from pathlib import Path

import httpx
import pytest
from fastapi import FastAPI

from codeharness.api.skills import make_skills_router
from codeharness.infrastructure.database import Database
from codeharness.infrastructure.models import PermissionMode, Workspace
from codeharness.infrastructure.repositories import WorkspaceRepository


@pytest.fixture(autouse=True)
def isolated_home(monkeypatch, tmp_path):
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))


def write_skill(
    directory: Path,
    *,
    name: str = "code-review",
    description: str = "Review code for correctness",
) -> Path:
    skill_dir = directory / name
    skill_dir.mkdir(parents=True)
    (skill_dir / "SKILL.md").write_text(
        "---\n"
        f"name: {name}\n"
        f"description: {description}\n"
        "license: MIT\n"
        "compatibility: CodeHarness 1.x\n"
        "metadata:\n"
        "  version: \"1.0.0\"\n"
        "---\n\n"
        "# Instructions\n\nReview the change.\n",
        encoding="utf-8",
    )
    return skill_dir


@asynccontextmanager
async def skills_client(tmp_path: Path):
    data_dir = tmp_path / "data"
    workspace_root = tmp_path / "workspace"
    workspace_root.mkdir()
    database = Database(tmp_path / "skills-api.db")
    await database.initialize()
    try:
        async with database.get_session() as session:
            await WorkspaceRepository(session).create(
                Workspace(
                    id="workspace",
                    name="Workspace",
                    root_path=str(workspace_root),
                    permission_mode=PermissionMode.READ_ONLY,
                    created_at=datetime.now(),
                )
            )
            await session.commit()
        app = FastAPI()
        app.include_router(make_skills_router(lambda: database, lambda: data_dir))
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://test",
        ) as client:
            yield client, data_dir, workspace_root
    finally:
        await database.close()


@pytest.mark.asyncio
async def test_skills_api_lists_global_without_workspace_and_project_with_workspace(
    tmp_path: Path,
):
    async with skills_client(tmp_path) as (client, data_dir, workspace_root):
        write_skill(data_dir / "skills", description="Global review")
        write_skill(
            workspace_root / ".agents" / "skills",
            description="Project review",
        )

        global_only = await client.get("/api/skills")
        assert global_only.status_code == 200
        data = global_only.json()
        assert data["total"] == 1
        assert data["items"][0]["scope"] == "global"
        assert data["items"][0]["status"] == "untrusted"

        scoped = await client.get("/api/skills", params={"workspace_id": "workspace"})
        assert scoped.status_code == 200
        items = scoped.json()["items"]
        project = next(item for item in items if item["scope"] == "project")
        global_item = next(item for item in items if item["scope"] == "global")
        assert project["effective"] is True
        assert project["status"] == "untrusted"
        assert global_item["effective"] is False
        assert global_item["status"] == "shadowed"
        assert global_item["shadowed_by_id"] == project["id"]

        write_skill(data_dir / "skills", name="release-notes")
        refreshed = await client.post("/api/skills/refresh")
        assert refreshed.status_code == 200
        assert "release-notes" in {
            item["name"] for item in refreshed.json()["items"]
        }


@pytest.mark.asyncio
async def test_skills_api_import_trust_policy_preview_and_managed_remove(
    tmp_path: Path,
):
    async with skills_client(tmp_path) as (client, _data_dir, workspace_root):
        source = tmp_path / "source"
        skill = write_skill(source, description="Imported review")
        references = skill / "references"
        references.mkdir()
        (references / "security.md").write_text(
            "Check secrets and unsafe input.",
            encoding="utf-8",
        )

        discovered = await client.post(
            "/api/skills/discover",
            json={"source_dir": str(source), "workspace_id": "workspace"},
        )
        assert discovered.status_code == 200
        candidate = discovered.json()["candidates"][0]
        assert candidate["writable"] is True
        assert candidate["error"] is None

        imported = await client.post(
            "/api/skills/import",
            json={
                "candidate_ids": [candidate["candidate_id"]],
                "scope": "project",
                "workspace_id": "workspace",
            },
        )
        assert imported.status_code == 200
        result = imported.json()["results"][0]
        assert result["status"] == "imported"
        skill_id = result["skill_id"]

        listed = await client.get(
            "/api/skills",
            params={"workspace_id": "workspace"},
        )
        item = next(
            item for item in listed.json()["items"] if item["id"] == skill_id
        )
        assert item["managed"] is True
        assert item["status"] == "untrusted"

        trusted = await client.patch(
            f"/api/skills/{skill_id}",
            params={"workspace_id": "workspace"},
            json={"trusted": True},
        )
        assert trusted.status_code == 200
        assert trusted.json()["trusted"] is True
        assert trusted.json()["status"] == "available"

        manual = await client.patch(
            f"/api/skills/{skill_id}",
            params={"workspace_id": "workspace"},
            json={"policy": "manual"},
        )
        assert manual.status_code == 200
        assert manual.json()["configured_policy"] == "manual"
        assert manual.json()["policy"] == "manual"

        detail = await client.get(
            f"/api/skills/{skill_id}",
            params={"workspace_id": "workspace"},
        )
        assert detail.status_code == 200
        payload = detail.json()
        assert payload["content"].startswith("# Instructions")
        assert payload["version"] == "1.0.0"
        assert payload["license"] == "MIT"
        assert payload["compatibility"] == "CodeHarness 1.x"
        assert payload["resources"] == ["references/security.md"]

        files = await client.get(
            f"/api/skills/{skill_id}/files",
            params={"workspace_id": "workspace"},
        )
        assert files.status_code == 200
        assert files.json()["files"] == ["references/security.md"]

        preview = await client.get(
            f"/api/skills/{skill_id}/file",
            params={
                "workspace_id": "workspace",
                "path": "references/security.md",
            },
        )
        assert preview.status_code == 200
        assert "Check secrets" in preview.json()["content"]

        removed = await client.delete(
            f"/api/skills/{skill_id}",
            params={"workspace_id": "workspace"},
        )
        assert removed.status_code == 204
        target = workspace_root / ".agents" / "skills" / "code-review"
        assert not target.exists()

        remaining = await client.get(
            "/api/skills",
            params={"workspace_id": "workspace"},
        )
        assert remaining.json()["total"] == 0


@pytest.mark.asyncio
async def test_skills_api_imports_global_without_workspace(tmp_path: Path):
    async with skills_client(tmp_path) as (client, data_dir, _workspace_root):
        source = tmp_path / "source"
        write_skill(source)

        discovered = await client.post(
            "/api/skills/discover",
            json={"source_dir": str(source)},
        )
        candidate = discovered.json()["candidates"][0]
        imported = await client.post(
            "/api/skills/import",
            json={
                "candidate_ids": [candidate["candidate_id"]],
                "scope": "global",
            },
        )
        assert imported.json()["results"][0]["status"] == "imported"
        assert (data_dir / "skills" / "code-review" / "SKILL.md").is_file()

        listed = await client.get("/api/skills")
        assert listed.json()["items"][0]["scope"] == "global"
        assert listed.json()["items"][0]["managed"] is True


@pytest.mark.asyncio
async def test_skills_api_rejects_resource_path_traversal(tmp_path: Path):
    async with skills_client(tmp_path) as (client, data_dir, _workspace_root):
        write_skill(data_dir / "skills")
        listed = await client.get("/api/skills")
        skill_id = listed.json()["items"][0]["id"]

        response = await client.get(
            f"/api/skills/{skill_id}/file",
            params={"path": "../outside.md"},
        )
        assert response.status_code == 400
