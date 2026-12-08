"""Git worktree isolation for workspace-bound agent runs."""
from __future__ import annotations

import asyncio
import os
import re
import subprocess
from dataclasses import dataclass, field
from pathlib import Path


class WorktreeError(ValueError):
    """A worktree could not be created or safely removed."""

    code = "WORKTREE_ERROR"


@dataclass(frozen=True)
class RepositoryInfo:
    """Repository identity used as the worktree base."""

    workspace_path: Path
    repository_root: Path
    relative_workspace: Path
    head: str
    parent_changes: list[str] = field(default_factory=list)
    conflicts: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class WorktreeInfo:
    """One provisioned worktree and its child workspace path."""

    workspace_path: Path
    worktree_root: Path
    repository_root: Path
    relative_workspace: Path
    branch: str
    base_commit: str
    parent_changes: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


@dataclass
class WorktreeStatus:
    """Observed state relative to the worktree base."""

    head: str
    changed_files: list[str]
    staged_files: list[str]
    unstaged_files: list[str]
    untracked_files: list[str]
    ignored_files: list[str]
    conflicted_files: list[str]
    head_changed: bool
    clean: bool
    safe_to_remove: bool
    reason: str | None = None


_SAFE_ID = re.compile(r"^[A-Za-z0-9_-]{1,120}$")


async def _git(
    cwd: Path,
    arguments: list[str],
    *,
    check: bool = True,
) -> subprocess.CompletedProcess[str]:
    environment = {
        **os.environ,
        "GIT_TERMINAL_PROMPT": "0",
        "LC_ALL": "C",
    }

    def run() -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            ["git", "-C", str(cwd), *arguments],
            capture_output=True,
            text=True,
            env=environment,
            timeout=120,
            check=False,
        )

    try:
        completed = await asyncio.to_thread(run)
    except (FileNotFoundError, OSError) as error:
        raise WorktreeError(f"Git is unavailable: {error}") from error
    except subprocess.TimeoutExpired as error:
        raise WorktreeError("Git command timed out") from error
    if check and completed.returncode != 0:
        detail = completed.stderr.strip() or completed.stdout.strip()
        raise WorktreeError(detail or "Git command failed")
    return completed


def _parse_porcelain(data: bytes | str) -> list[tuple[str, str]]:
    text = data.decode("utf-8", errors="replace") if isinstance(data, bytes) else data
    fields = text.split("\0")
    entries: list[tuple[str, str]] = []
    index = 0
    while index < len(fields):
        item = fields[index]
        index += 1
        if not item:
            continue
        if len(item) < 4:
            continue
        status = item[:2]
        path = item[3:]
        entries.append((status, path))
        if any(marker in status for marker in ("R", "C")) and index < len(fields):
            index += 1
    return entries


async def inspect_repository(workspace_path: Path) -> RepositoryInfo:
    """Validate a Git workspace and record its current HEAD and parent state."""
    workspace = workspace_path.expanduser().resolve()
    if not workspace.exists() or not workspace.is_dir():
        raise WorktreeError(f"Workspace is not a directory: {workspace}")
    root_result = await _git(
        workspace,
        ["rev-parse", "--show-toplevel"],
        check=False,
    )
    if root_result.returncode != 0:
        raise WorktreeError("Workspace is not inside a Git repository")
    repository_root = Path(root_result.stdout.strip()).resolve()
    try:
        relative = workspace.relative_to(repository_root)
    except ValueError as error:
        raise WorktreeError("Workspace is outside the Git repository root") from error
    head_result = await _git(
        repository_root,
        ["rev-parse", "--verify", "HEAD"],
        check=False,
    )
    if head_result.returncode != 0:
        raise WorktreeError("Git repository has no HEAD commit")
    status_result = await _git(
        repository_root,
        [
            "status",
            "--porcelain=v1",
            "-z",
            "--untracked-files=all",
            "--ignored=matching",
        ],
    )
    conflicts_result = await _git(
        repository_root,
        ["diff", "--name-only", "--diff-filter=U", "-z"],
    )
    changes = [path for _, path in _parse_porcelain(status_result.stdout)]
    conflicts = [
        path
        for path in conflicts_result.stdout.split("\0")
        if path
    ]
    if conflicts:
        raise WorktreeError(
            "Parent repository has unresolved merge conflicts: "
            + ", ".join(conflicts[:10])
        )
    return RepositoryInfo(
        workspace_path=workspace,
        repository_root=repository_root,
        relative_workspace=relative,
        head=head_result.stdout.strip(),
        parent_changes=changes,
    )


async def create_worktree(
    workspace_path: Path,
    parent_run_id: str,
    child_run_id: str,
    *,
    managed_root: Path | None = None,
) -> WorktreeInfo:
    """Create a unique child worktree from the parent's current HEAD."""
    if not _SAFE_ID.fullmatch(parent_run_id):
        raise WorktreeError("Parent run ID is not safe for a worktree path")
    if not _SAFE_ID.fullmatch(child_run_id):
        raise WorktreeError("Child run ID is not safe for a worktree path")
    repository = await inspect_repository(workspace_path)
    root = (
        managed_root.expanduser().resolve()
        if managed_root is not None
        else Path.home() / ".codeharness" / "worktrees"
    )
    target = (root / parent_run_id / child_run_id).resolve()
    try:
        target.relative_to(root)
    except ValueError as error:
        raise WorktreeError("Worktree path escapes the managed root") from error
    if target.exists():
        raise WorktreeError(f"Worktree path already exists: {target}")
    branch = f"codeharness/{parent_run_id}/{child_run_id}"
    branch_exists = await _git(
        repository.repository_root,
        ["show-ref", "--verify", "--quiet", f"refs/heads/{branch}"],
        check=False,
    )
    if branch_exists.returncode == 0:
        raise WorktreeError(f"Worktree branch already exists: {branch}")
    if branch_exists.returncode not in {0, 1}:
        detail = (
            branch_exists.stderr.strip()
            or branch_exists.stdout.strip()
            or "Could not inspect worktree branch"
        )
        raise WorktreeError(detail)
    target.parent.mkdir(parents=True, exist_ok=True)
    await _git(
        repository.repository_root,
        [
            "worktree",
            "add",
            "-b",
            branch,
            str(target),
            repository.head,
        ],
    )
    child_workspace = (target / repository.relative_workspace).resolve()
    try:
        child_workspace.relative_to(target)
    except ValueError as error:
        raise WorktreeError("Child workspace escapes the worktree") from error
    warnings = []
    if repository.parent_changes:
        warnings.append(
            "Parent workspace has uncommitted or ignored changes that are not "
            "included in this worktree."
        )
    if not child_workspace.exists():
        child_workspace.mkdir(parents=True)
        warnings.append(
            "The workspace subdirectory has no tracked content at the base commit."
        )
    return WorktreeInfo(
        workspace_path=child_workspace,
        worktree_root=target,
        repository_root=repository.repository_root,
        relative_workspace=repository.relative_workspace,
        branch=branch,
        base_commit=repository.head,
        parent_changes=repository.parent_changes,
        warnings=warnings,
    )


async def inspect_worktree(info: WorktreeInfo) -> WorktreeStatus:
    """Return staged, unstaged, untracked, ignored, HEAD, and conflict state."""
    status_result = await _git(
        info.worktree_root,
        [
            "status",
            "--porcelain=v1",
            "-z",
            "--untracked-files=all",
            "--ignored=matching",
        ],
    )
    head_result = await _git(
        info.worktree_root,
        ["rev-parse", "--verify", "HEAD"],
    )
    conflict_result = await _git(
        info.worktree_root,
        ["diff", "--name-only", "--diff-filter=U", "-z"],
    )
    staged: set[str] = set()
    unstaged: set[str] = set()
    untracked: set[str] = set()
    ignored: set[str] = set()
    changed: set[str] = set()
    for status, path in _parse_porcelain(status_result.stdout):
        changed.add(path)
        if status == "??":
            untracked.add(path)
            continue
        if status == "!!":
            ignored.add(path)
            continue
        if status[0] not in {" ", "?"}:
            staged.add(path)
        if status[1] not in {" ", "?"}:
            unstaged.add(path)
    conflicts = sorted(
        path for path in conflict_result.stdout.split("\0") if path
    )
    changed.update(conflicts)
    head = head_result.stdout.strip()
    head_changed = head != info.base_commit
    clean = not changed and not head_changed
    reason = None
    if changed:
        reason = "Worktree has staged, unstaged, untracked, ignored, or conflicted files"
    elif head_changed:
        reason = "Worktree HEAD changed from its creation base"
    return WorktreeStatus(
        head=head,
        changed_files=sorted(changed),
        staged_files=sorted(staged),
        unstaged_files=sorted(unstaged),
        untracked_files=sorted(untracked),
        ignored_files=sorted(ignored),
        conflicted_files=conflicts,
        head_changed=head_changed,
        clean=clean,
        safe_to_remove=clean,
        reason=reason,
    )


async def cleanup_worktree(
    info: WorktreeInfo,
) -> tuple[WorktreeStatus, bool, str | None]:
    """Remove only an unchanged worktree, using Git's non-force commands."""
    status = await inspect_worktree(info)
    if not status.safe_to_remove:
        return status, False, status.reason
    removed = await _git(
        info.repository_root,
        ["worktree", "remove", str(info.worktree_root)],
        check=False,
    )
    if removed.returncode != 0:
        detail = removed.stderr.strip() or removed.stdout.strip()
        return status, False, detail or "Git refused to remove the worktree"
    deleted = await _git(
        info.repository_root,
        ["branch", "-d", info.branch],
        check=False,
    )
    if deleted.returncode != 0:
        detail = deleted.stderr.strip() or deleted.stdout.strip()
        return (
            status,
            False,
            "Worktree removed but branch was retained: "
            + (detail or "Git refused to delete the branch"),
        )
    return status, True, None
