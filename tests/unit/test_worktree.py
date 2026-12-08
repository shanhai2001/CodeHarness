"""Tests for Git worktree creation, inspection, and safe cleanup."""
import subprocess
from pathlib import Path

import pytest

from codeharness.workspace.worktree import (
    WorktreeError,
    cleanup_worktree,
    create_worktree,
    inspect_repository,
    inspect_worktree,
)


def git(repository: Path, *arguments: str, check: bool = True):
    return subprocess.run(
        ["git", "-C", str(repository), *arguments],
        capture_output=True,
        text=True,
        check=check,
    )


def repository(path: Path) -> Path:
    repository_path = path / "repo"
    repository_path.mkdir()
    git(repository_path, "init")
    git(repository_path, "config", "user.email", "test@example.com")
    git(repository_path, "config", "user.name", "Test")
    (repository_path / "subdir").mkdir()
    (repository_path / ".gitignore").write_text("*.log\n")
    (repository_path / "subdir" / "shared.txt").write_text("base\n")
    git(repository_path, "add", ".")
    git(repository_path, "commit", "-m", "base")
    return repository_path


@pytest.mark.asyncio
async def test_clean_worktree_uses_subdirectory_and_is_safely_removed(tmp_path):
    repo = repository(tmp_path)
    workspace = repo / "subdir"
    info = await create_worktree(
        workspace,
        "parent",
        "child",
        managed_root=tmp_path / "managed",
    )

    assert info.workspace_path == info.worktree_root / "subdir"
    assert (info.workspace_path / "shared.txt").read_text() == "base\n"
    assert info.branch == "codeharness/parent/child"

    status, cleaned, error = await cleanup_worktree(info)
    assert status.clean is True
    assert cleaned is True
    assert error is None
    assert not info.worktree_root.exists()
    assert info.branch not in git(repo, "branch", "--list", info.branch).stdout


@pytest.mark.asyncio
async def test_two_workers_modify_same_file_without_touching_parent(tmp_path):
    repo = repository(tmp_path)
    workspace = repo / "subdir"
    first = await create_worktree(
        workspace, "parent", "first", managed_root=tmp_path / "managed"
    )
    second = await create_worktree(
        workspace, "parent", "second", managed_root=tmp_path / "managed"
    )
    (first.workspace_path / "shared.txt").write_text("first\n")
    (second.workspace_path / "shared.txt").write_text("second\n")

    assert (workspace / "shared.txt").read_text() == "base\n"
    first_status = await inspect_worktree(first)
    second_status = await inspect_worktree(second)
    assert first_status.changed_files == ["subdir/shared.txt"]
    assert second_status.changed_files == ["subdir/shared.txt"]
    assert first_status.safe_to_remove is False


@pytest.mark.asyncio
async def test_dirty_parent_is_warned_and_excluded_from_worktree(tmp_path):
    repo = repository(tmp_path)
    workspace = repo / "subdir"
    (workspace / "shared.txt").write_text("uncommitted parent change\n")
    (workspace / "untracked.txt").write_text("parent only\n")
    head_before = git(repo, "rev-parse", "HEAD").stdout.strip()

    info = await create_worktree(
        workspace, "parent", "child", managed_root=tmp_path / "managed"
    )

    assert (info.workspace_path / "shared.txt").read_text() == "base\n"
    assert not (info.workspace_path / "untracked.txt").exists()
    assert any("uncommitted" in warning for warning in info.warnings)
    assert git(repo, "rev-parse", "HEAD").stdout.strip() == head_before
    assert (workspace / "shared.txt").read_text() == "uncommitted parent change\n"


@pytest.mark.asyncio
async def test_untracked_file_prevents_cleanup(tmp_path):
    repo = repository(tmp_path)
    info = await create_worktree(
        repo / "subdir",
        "parent",
        "child",
        managed_root=tmp_path / "managed",
    )
    (info.workspace_path / "new.txt").write_text("keep me\n")

    status = await inspect_worktree(info)
    _, cleaned, reason = await cleanup_worktree(info)

    assert status.untracked_files == ["subdir/new.txt"]
    assert cleaned is False
    assert "untracked" in (reason or "")
    assert (info.workspace_path / "new.txt").exists()


@pytest.mark.asyncio
async def test_new_commit_retains_worktree_and_branch(tmp_path):
    repo = repository(tmp_path)
    info = await create_worktree(
        repo / "subdir",
        "parent",
        "child",
        managed_root=tmp_path / "managed",
    )
    (info.workspace_path / "shared.txt").write_text("committed\n")
    git(info.worktree_root, "add", "subdir/shared.txt")
    git(info.worktree_root, "commit", "-m", "child")

    status, cleaned, reason = await cleanup_worktree(info)

    assert status.head_changed is True
    assert status.safe_to_remove is False
    assert cleaned is False
    assert "HEAD" in (reason or "")
    assert info.worktree_root.exists()
    assert info.branch in git(repo, "branch", "--list", info.branch).stdout


@pytest.mark.asyncio
async def test_ignored_file_prevents_cleanup(tmp_path):
    repo = repository(tmp_path)
    info = await create_worktree(
        repo / "subdir",
        "parent",
        "child",
        managed_root=tmp_path / "managed",
    )
    (info.workspace_path / "build.log").write_text("local output\n")

    status = await inspect_worktree(info)
    _, cleaned, reason = await cleanup_worktree(info)

    assert status.ignored_files == ["subdir/build.log"]
    assert cleaned is False
    assert "ignored" in (reason or "")
    assert (info.workspace_path / "build.log").exists()


@pytest.mark.asyncio
async def test_non_git_workspace_and_unresolved_conflicts_are_rejected(tmp_path):
    plain = tmp_path / "plain"
    plain.mkdir()
    with pytest.raises(WorktreeError, match="not inside a Git repository"):
        await create_worktree(
            plain, "parent", "child", managed_root=tmp_path / "managed"
        )

    repo = repository(tmp_path)
    main_branch = git(repo, "branch", "--show-current").stdout.strip()
    git(repo, "switch", "-c", "side")
    (repo / "subdir" / "shared.txt").write_text("side\n")
    git(repo, "add", ".")
    git(repo, "commit", "-m", "side")
    git(repo, "switch", main_branch)
    (repo / "subdir" / "shared.txt").write_text("main\n")
    git(repo, "add", ".")
    git(repo, "commit", "-m", "main")
    assert git(repo, "merge", "side", check=False).returncode != 0

    with pytest.raises(WorktreeError, match="merge conflicts"):
        await inspect_repository(repo / "subdir")
