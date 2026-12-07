"""Filesystem discovery, caching and same-name conflict resolution."""
import hashlib
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

from codeharness.skills.models import (
    InvocationPolicy,
    SkillRecord,
    SkillScope,
)
from codeharness.skills.parser import SkillParseError, parse_skill_directory


@dataclass(frozen=True)
class DiscoveryRoot:
    path: Path
    scope: SkillScope
    priority: int


def _skill_id(scope: SkillScope, workspace_id: str | None, path: Path) -> str:
    key = f"{scope.value}\0{workspace_id or ''}\0{path.resolve()}"
    return "skill_" + hashlib.sha256(key.encode("utf-8")).hexdigest()[:24]


class SkillRegistry:
    """Discover direct child Skill directories and retain an mtime cache."""

    def __init__(
        self,
        *,
        data_dir: Path,
        workspace_id: str | None = None,
        workspace_path: Path | None = None,
        home: Path | None = None,
    ) -> None:
        self.data_dir = data_dir.expanduser().resolve()
        self.workspace_id = workspace_id
        self.workspace_path = workspace_path.resolve() if workspace_path else None
        self.home = (home or Path.home()).expanduser().resolve()
        self._cache: dict[Path, tuple[Any, list[SkillRecord]]] = {}

    def roots(self) -> list[DiscoveryRoot]:
        project: list[DiscoveryRoot] = []
        if self.workspace_path is not None:
            project = [
                DiscoveryRoot(self.workspace_path / ".agents" / "skills", SkillScope.PROJECT, 0),
                DiscoveryRoot(self.workspace_path / ".codeharness" / "skills", SkillScope.PROJECT, 1),
                DiscoveryRoot(self.workspace_path / ".claude" / "skills", SkillScope.PROJECT, 2),
                DiscoveryRoot(self.workspace_path / ".opencode" / "skills", SkillScope.PROJECT, 3),
            ]
        global_roots = [
            DiscoveryRoot(self.data_dir / "skills", SkillScope.GLOBAL, 0),
            DiscoveryRoot(self.home / ".agents" / "skills", SkillScope.GLOBAL, 1),
            DiscoveryRoot(self.home / ".claude" / "skills", SkillScope.GLOBAL, 2),
        ]
        # Project scope always outranks global scope; within a scope the index
        # is the configured compatibility order.
        return project + global_roots

    @staticmethod
    def _root_signature(root: Path) -> tuple[Any, ...] | None:
        if not root.exists() or not root.is_dir() or root.is_symlink():
            return None
        try:
            root_stat = root.stat()
            signature: list[Any] = [root_stat.st_mtime_ns]
            for entry in sorted(root.iterdir(), key=lambda item: item.name):
                if entry.name.startswith(".") or entry.is_symlink() or not entry.is_dir():
                    continue
                skill_file = entry / "SKILL.md"
                signature.append(
                    (
                        entry.name,
                        entry.stat().st_mtime_ns,
                        skill_file.stat().st_mtime_ns if skill_file.exists() else None,
                    )
                )
            return tuple(signature)
        except OSError:
            return None

    def _record(
        self,
        directory: Path,
        root: DiscoveryRoot,
        *,
        error: str | None = None,
    ) -> SkillRecord:
        resolved = directory.resolve()
        workspace_id = self.workspace_id if root.scope is SkillScope.PROJECT else None
        identifier = _skill_id(root.scope, workspace_id, resolved)
        if error is not None:
            return SkillRecord(
                id=identifier,
                name=directory.name,
                description="",
                directory=resolved,
                scope=root.scope,
                workspace_id=workspace_id,
                source_root=root.path.resolve(),
                policy=InvocationPolicy.AUTO,
                configured_policy=InvocationPolicy.AUTO,
                trusted=False,
                managed=False,
                effective=False,
                error=error,
                issues=(error,),
            )
        parsed = parse_skill_directory(resolved)
        return SkillRecord(
            id=identifier,
            name=parsed.name,
            description=parsed.description,
            directory=resolved,
            scope=root.scope,
            workspace_id=workspace_id,
            source_root=root.path.resolve(),
            policy=InvocationPolicy.AUTO,
            configured_policy=InvocationPolicy.AUTO,
            trusted=False,
            managed=False,
            effective=True,
            version=parsed.version,
            license=parsed.license,
            compatibility=parsed.compatibility,
            metadata=parsed.metadata,
            frontmatter=parsed.frontmatter,
            allowed_tools=parsed.allowed_tools,
            content=parsed.content,
            resources=parsed.resources,
            content_hash=parsed.content_hash,
            directory_hash=parsed.directory_hash,
        )

    def _scan_root(self, root: DiscoveryRoot, force: bool) -> list[SkillRecord]:
        signature = self._root_signature(root.path)
        cached = self._cache.get(root.path)
        if not force and cached is not None and cached[0] == signature:
            return cached[1]
        records: list[SkillRecord] = []
        if signature is None:
            self._cache[root.path] = (signature, records)
            return records
        try:
            entries = sorted(root.path.iterdir(), key=lambda item: item.name)
        except OSError:
            self._cache[root.path] = (signature, records)
            return records
        for entry in entries:
            if entry.name.startswith(".") or entry.is_symlink() or not entry.is_dir():
                continue
            if not (entry / "SKILL.md").exists():
                continue
            try:
                records.append(self._record(entry, root))
            except (SkillParseError, OSError, ValueError) as error:
                records.append(self._record(entry, root, error=str(error)))
        self._cache[root.path] = (signature, records)
        return records

    def discover(self, *, force: bool = False) -> list[SkillRecord]:
        by_name: dict[str, list[SkillRecord]] = {}
        ordered: list[SkillRecord] = []
        for root in self.roots():
            for record in self._scan_root(root, force):
                ordered.append(record)
                by_name.setdefault(record.name, []).append(record)

        resolved: list[SkillRecord] = []
        for record in ordered:
            candidates = by_name.get(record.name, [])
            winner = min(candidates, key=lambda item: self._priority(item))
            if record.id == winner.id:
                resolved.append(
                    replace(record, effective=record.error is None)
                )
            else:
                resolved.append(
                    replace(
                        record,
                        effective=False,
                        shadowed_by_id=winner.id,
                        shadowed_reason=(
                            f"同名 Skill 已被更高优先级的 {winner.scope.value} "
                            f"作用域条目覆盖"
                        ),
                    )
                )
        return sorted(
            resolved,
            key=lambda item: (item.scope is SkillScope.GLOBAL, item.source_root, item.name),
        )

    def _priority(self, record: SkillRecord) -> tuple[int, int, str]:
        root_priority = next(
            (
                root.priority
                for root in self.roots()
                if root.scope is record.scope and root.path.resolve() == record.source_root
            ),
            999,
        )
        return (
            0 if record.scope is SkillScope.PROJECT else 1,
            root_priority,
            record.directory.as_posix(),
        )

    def get(self, skill_id: str, *, force: bool = False) -> SkillRecord | None:
        return next(
            (record for record in self.discover(force=force) if record.id == skill_id),
            None,
        )

    def refresh(self) -> list[SkillRecord]:
        self._cache.clear()
        return self.discover(force=True)
