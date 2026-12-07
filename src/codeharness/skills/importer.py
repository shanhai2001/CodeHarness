"""Preview, copy and remove locally imported Skill directories."""
import secrets
import shutil
import time
import uuid
from dataclasses import dataclass
from pathlib import Path

from codeharness.skills.models import SkillScope
from codeharness.skills.parser import (
    SkillParseError,
    inspect_skill_directory,
    parse_skill_directory,
)
from codeharness.skills.registry import _skill_id
from codeharness.skills.service import SkillManager, SkillService
from codeharness.skills.state import SkillStateStore


@dataclass
class ImportCandidate:
    candidate_id: str
    source_directory: Path
    name: str
    description: str
    directory_hash: str | None
    error: str | None = None


@dataclass
class ImportResult:
    name: str
    status: str
    skill_id: str | None = None
    message: str = ""


@dataclass
class _CachedCandidate:
    source_directory: Path
    name: str
    directory_hash: str
    workspace_id: str | None
    expires_at: float


class SkillImporter:
    """Local directory importer with atomic replacement and managed removal."""

    def __init__(self, manager: SkillManager) -> None:
        self.manager = manager
        self.store: SkillStateStore = manager.store
        self._candidates: dict[str, _CachedCandidate] = {}

    def _service(self, workspace_id: str | None, workspace_path: Path | None) -> SkillService:
        return self.manager.service(workspace_id, workspace_path)

    def discover(
        self,
        source_dir: Path,
        *,
        workspace_id: str | None,
        workspace_path: Path | None,
    ) -> list[ImportCandidate]:
        source = source_dir.expanduser()
        if source.is_symlink():
            raise SkillParseError("导入源目录不能是符号链接")
        resolved = source.resolve(strict=True)
        if not resolved.is_dir():
            raise SkillParseError("导入源不是目录")
        candidates: list[ImportCandidate] = []
        directories = (
            [resolved]
            if (resolved / "SKILL.md").exists()
            else [
                entry
                for entry in sorted(resolved.iterdir(), key=lambda item: item.name)
                if not entry.name.startswith(".")
                and not entry.is_symlink()
                and entry.is_dir()
                and (entry / "SKILL.md").exists()
            ]
        )
        if not directories:
            raise SkillParseError("所选目录中没有包含 SKILL.md 的 Skill")
        for directory in directories:
            token = secrets.token_urlsafe(24)
            try:
                parsed = parse_skill_directory(directory)
            except (SkillParseError, OSError) as error:
                candidates.append(
                    ImportCandidate(
                        candidate_id="",
                        source_directory=directory,
                        name=directory.name,
                        description="",
                        directory_hash=None,
                        error=str(error),
                    )
                )
                continue
            self._candidates[token] = _CachedCandidate(
                source_directory=directory.resolve(),
                name=parsed.name,
                directory_hash=parsed.directory_hash,
                workspace_id=workspace_id,
                expires_at=time.monotonic() + 900,
            )
            candidates.append(
                ImportCandidate(
                    candidate_id=token,
                    source_directory=directory.resolve(),
                    name=parsed.name,
                    description=parsed.description,
                    directory_hash=parsed.directory_hash,
                )
            )
        # Keep the service available for the caller's workspace; discovery is
        # read-only and also proves the workspace can be resolved.
        self._service(workspace_id, workspace_path)
        return candidates

    def _target_root(
        self,
        scope: SkillScope,
        workspace_path: Path | None,
    ) -> Path:
        if scope is SkillScope.PROJECT:
            if workspace_path is None:
                raise SkillParseError("导入到项目作用域需要先选择工作空间")
            return (workspace_path / ".agents" / "skills").resolve()
        return (self.manager.data_dir / "skills").resolve()

    def import_selected(
        self,
        *,
        candidate_ids: list[str],
        scope: SkillScope,
        workspace_id: str | None,
        workspace_path: Path | None,
        overwrite: bool = False,
    ) -> list[ImportResult]:
        target_root = self._target_root(scope, workspace_path)
        target_root.mkdir(parents=True, exist_ok=True)
        results: list[ImportResult] = []
        for token in candidate_ids:
            cached = self._candidates.get(token)
            if cached is None or cached.expires_at < time.monotonic():
                results.append(ImportResult(name="", status="error", message="导入候选已过期，请重新扫描"))
                continue
            if cached.workspace_id != workspace_id:
                results.append(ImportResult(name=cached.name, status="error", message="导入候选不属于当前工作空间"))
                continue
            try:
                parsed = parse_skill_directory(cached.source_directory)
            except (SkillParseError, OSError) as error:
                results.append(ImportResult(name=cached.name, status="error", message=str(error)))
                continue
            if (
                parsed.name != cached.name
                or parsed.directory_hash != cached.directory_hash
            ):
                results.append(
                    ImportResult(
                        name=cached.name,
                        status="error",
                        message="导入源在预览后发生变化，请重新扫描",
                    )
                )
                continue
            target = target_root / cached.name
            backup: Path | None = None
            temporary = target_root / f".import-{uuid.uuid4().hex}"
            moved = False
            try:
                if target.exists() or target.is_symlink():
                    imported = self._managed_record_for_path(target, scope, workspace_id)
                    if not overwrite:
                        raise SkillParseError("目标目录已存在")
                    if imported is None:
                        raise SkillParseError("目标目录不是由 CodeHarness 导入，不能覆盖")
                    backup = target_root / f".backup-{uuid.uuid4().hex}"
                    target.rename(backup)
                shutil.copytree(
                    cached.source_directory,
                    temporary,
                    symlinks=False,
                    copy_function=shutil.copy2,
                )
                _, copied_hash = inspect_skill_directory(temporary)
                if copied_hash != cached.directory_hash:
                    raise SkillParseError("复制后的 Skill 校验失败")
                temporary.rename(target)
                moved = True
                new_id = _skill_id(scope, workspace_id if scope is SkillScope.PROJECT else None, target)
                self.store.set_import(
                    new_id,
                    name=cached.name,
                    target_path=str(target),
                    scope=scope.value,
                    workspace_id=workspace_id if scope is SkillScope.PROJECT else None,
                    source_path=str(cached.source_directory),
                    imported_at=time.time(),
                )
                if backup is not None:
                    shutil.rmtree(backup)
                results.append(
                    ImportResult(
                        name=cached.name,
                        status="imported",
                        skill_id=new_id,
                        message="已导入，确认信任后方可使用",
                    )
                )
            except Exception as error:
                if temporary.exists():
                    shutil.rmtree(temporary, ignore_errors=True)
                if moved and target.exists():
                    shutil.rmtree(target, ignore_errors=True)
                if backup is not None and backup.exists() and not target.exists():
                    backup.rename(target)
                results.append(ImportResult(name=cached.name, status="error", message=str(error)))
            finally:
                self._candidates.pop(token, None)
        self.manager.invalidate()
        return results

    def _managed_record_for_path(
        self,
        target: Path,
        scope: SkillScope,
        workspace_id: str | None,
    ) -> dict | None:
        target_id = _skill_id(scope, workspace_id if scope is SkillScope.PROJECT else None, target)
        imported = self.store.imported(target_id)
        if imported is None:
            return None
        if Path(str(imported.get("target_path"))).resolve() != target.resolve():
            return None
        return imported

    def remove(
        self,
        skill_id: str,
        *,
        workspace_id: str | None,
        workspace_path: Path | None,
    ) -> None:
        service = self._service(workspace_id, workspace_path)
        record = service.get(skill_id)
        imported = self.store.imported(skill_id)
        if not imported or not record.managed:
            raise SkillParseError("外部发现的 Skill 不能从管理页删除")
        recorded_target = Path(str(imported.get("target_path")))
        if recorded_target.is_symlink():
            raise SkillParseError("拒绝删除符号链接指向的 Skill 目录")
        target = recorded_target.resolve(strict=True)
        if not target.is_dir():
            raise SkillParseError("拒绝删除非普通 Skill 目录")
        roots = [
            (self.manager.data_dir / "skills").resolve(),
            *(
                [(workspace_path / ".agents" / "skills").resolve()]
                if workspace_path is not None
                else []
            ),
        ]
        if not any(target.parent == root for root in roots):
            raise SkillParseError("Skill 目录不在受管理的主目录内")
        shutil.rmtree(target)
        self.store.remove_import(skill_id)
        self.manager.invalidate()
