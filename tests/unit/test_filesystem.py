"""Tests for file system operations."""
from pathlib import Path

import pytest

from codeharness.workspace.filesystem import FileSystem, SecurityError


@pytest.fixture
def fs(tmp_path: Path):
    """Create a file system instance with temporary workspace."""
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    return FileSystem(workspace)


@pytest.fixture
def sample_file(fs: FileSystem):
    """Create a sample file in workspace."""
    content = "line 1\nline 2\nline 3\n"
    result = fs.write_file("test.txt", content, expected_hash=None)
    assert result["status"] == "success"
    return "test.txt", content, result["hash"]


def test_filesystem_initialization(tmp_path: Path):
    """Test FileSystem initialization."""
    workspace = tmp_path / "workspace"
    workspace.mkdir()

    fs = FileSystem(workspace)
    assert fs.root_path == workspace.resolve()


def test_filesystem_requires_existing_directory(tmp_path: Path):
    """Test FileSystem requires existing directory."""
    # Non-existent path
    with pytest.raises(ValueError, match="does not exist"):
        FileSystem(tmp_path / "nonexistent")

    # File instead of directory
    file_path = tmp_path / "file.txt"
    file_path.write_text("test")
    with pytest.raises(ValueError, match="not a directory"):
        FileSystem(file_path)


def test_validate_path_accepts_safe_paths(fs: FileSystem):
    """Test validate_path accepts paths within workspace."""
    # Relative path
    assert fs.validate_path("test.txt")
    assert fs.validate_path("subdir/file.txt")
    assert fs.validate_path("./file.txt")

    # Absolute path within workspace
    absolute = fs.root_path / "test.txt"
    assert fs.validate_path(str(absolute))


def test_validate_path_rejects_outside_workspace(fs: FileSystem):
    """Test validate_path rejects paths outside workspace."""
    # Parent directory
    with pytest.raises(SecurityError, match="outside workspace"):
        fs.validate_path("../outside.txt")

    # Absolute path outside
    with pytest.raises(SecurityError, match="outside workspace"):
        fs.validate_path("/etc/passwd")


def test_validate_path_rejects_external_symlinks(fs: FileSystem, tmp_path: Path):
    """Test validate_path rejects symlinks pointing outside workspace."""
    # Create external file
    external = tmp_path / "external.txt"
    external.write_text("external")

    # Create symlink pointing outside
    link = fs.root_path / "link.txt"
    link.symlink_to(external)

    with pytest.raises(SecurityError, match="outside workspace"):
        fs.validate_path("link.txt")


def test_read_file_success(fs: FileSystem, sample_file):
    """Test reading a file."""
    path, content, hash_val = sample_file

    result = fs.read_file(path)
    assert result["status"] == "success"
    assert result["hash"] == hash_val
    assert result["total_lines"] == 3
    assert result["truncated"] is False
    assert "1\tline 1" in result["content"]
    assert "2\tline 2" in result["content"]


def test_read_file_with_offset_and_limit(fs: FileSystem):
    """Test reading file with offset and limit."""
    content = "\n".join([f"line {i}" for i in range(100)])
    fs.write_file("large.txt", content, expected_hash=None)

    # Read middle section
    result = fs.read_file("large.txt", offset=10, limit=5)
    assert result["status"] == "success"
    assert result["total_lines"] == 100
    assert result["truncated"] is True
    assert "11\tline 10" in result["content"]
    assert "15\tline 14" in result["content"]


def test_read_file_not_found(fs: FileSystem):
    """Test reading non-existent file."""
    result = fs.read_file("nonexistent.txt")
    assert result["status"] == "error"
    assert "not found" in result["error"].lower()


def test_write_file_creates_new_file(fs: FileSystem):
    """Test creating a new file."""
    result = fs.write_file("new.txt", "content", expected_hash=None)
    assert result["status"] == "success"
    assert "hash" in result

    # Verify file exists
    file_path = fs.root_path / "new.txt"
    assert file_path.exists()
    assert file_path.read_text() == "content"


def test_write_file_rejects_existing_without_hash(fs: FileSystem, sample_file):
    """Test write_file rejects overwriting without hash."""
    path, _, _ = sample_file

    result = fs.write_file(path, "new content", expected_hash=None)
    assert result["status"] == "error"
    assert "already exists" in result["error"]


def test_write_file_overwrites_with_correct_hash(fs: FileSystem, sample_file):
    """Test overwriting file with correct hash."""
    path, old_content, old_hash = sample_file

    new_content = "updated content"
    result = fs.write_file(path, new_content, expected_hash=old_hash)
    assert result["status"] == "success"

    # Verify content updated
    file_path = fs.root_path / path
    assert file_path.read_text() == new_content


def test_write_file_rejects_wrong_hash(fs: FileSystem, sample_file):
    """Test write_file rejects wrong hash."""
    path, _, _ = sample_file

    result = fs.write_file(path, "new content", expected_hash="sha256:wrong")
    assert result["status"] == "error"
    assert "mismatch" in result["error"].lower()


def test_write_file_creates_parent_directories(fs: FileSystem):
    """Test write_file creates parent directories."""
    result = fs.write_file("subdir/nested/file.txt", "content", expected_hash=None)
    assert result["status"] == "success"

    file_path = fs.root_path / "subdir/nested/file.txt"
    assert file_path.exists()


def test_list_files_directory(fs: FileSystem):
    """Test listing directory contents."""
    # Create some files and directories
    fs.write_file("file1.txt", "content1", expected_hash=None)
    fs.write_file("file2.txt", "content2", expected_hash=None)
    (fs.root_path / "subdir").mkdir()

    result = fs.list_files(".")
    assert result["status"] == "success"
    assert result["truncated"] is False

    entries = result["entries"]
    names = [e["name"] for e in entries]
    assert "file1.txt" in names
    assert "file2.txt" in names
    assert "subdir" in names

    # Check types
    for entry in entries:
        if entry["name"] == "subdir":
            assert entry["type"] == "directory"
        else:
            assert entry["type"] == "file"
            assert "size" in entry


def test_list_files_not_found(fs: FileSystem):
    """Test listing non-existent directory."""
    result = fs.list_files("nonexistent")
    assert result["status"] == "error"
    assert "not found" in result["error"].lower()


def test_edit_file_success(fs: FileSystem, sample_file):
    """Test editing a file."""
    path, content, hash_val = sample_file

    result = fs.edit_file(path, "line 2", "LINE TWO", hash_val)
    assert result["status"] == "success"

    # Verify content
    new_content = (fs.root_path / path).read_text()
    assert "LINE TWO" in new_content
    assert "line 2" not in new_content


def test_edit_file_text_not_found(fs: FileSystem, sample_file):
    """Test edit_file fails when text not found."""
    path, _, hash_val = sample_file

    result = fs.edit_file(path, "nonexistent text", "new text", hash_val)
    assert result["status"] == "error"
    assert "not found" in result["error"].lower()


def test_edit_file_multiple_matches(fs: FileSystem):
    """Test edit_file fails with multiple matches."""
    content = "duplicate\nline\nduplicate\n"
    result = fs.write_file("dup.txt", content, expected_hash=None)
    hash_val = result["hash"]

    result = fs.edit_file("dup.txt", "duplicate", "single", hash_val)
    assert result["status"] == "error"
    assert "2 times" in result["error"]


def test_edit_file_hash_mismatch(fs: FileSystem, sample_file):
    """Test edit_file rejects wrong hash."""
    path, _, _ = sample_file

    result = fs.edit_file(path, "line 2", "new", "sha256:wrong")
    assert result["status"] == "error"
    assert "mismatch" in result["error"].lower()


def test_grep_in_file(fs: FileSystem):
    """Test searching in a single file."""
    fs.write_file("test.txt", "foo\nbar\nfoo\n", expected_hash=None)

    result = fs.grep("foo", "test.txt")
    assert result["status"] == "success"
    assert len(result["matches"]) == 2
    assert result["matches"][0]["line"] == 1
    assert result["matches"][1]["line"] == 3


def test_grep_in_directory(fs: FileSystem):
    """Test searching in directory."""
    fs.write_file("file1.txt", "apple\nbanana\n", expected_hash=None)
    fs.write_file("file2.txt", "banana\ncherry\n", expected_hash=None)

    result = fs.grep("banana", ".")
    assert result["status"] == "success"
    assert len(result["matches"]) == 2

    files = [m["file"] for m in result["matches"]]
    assert "file1.txt" in files
    assert "file2.txt" in files


def test_grep_respects_limit(fs: FileSystem):
    """Test grep respects limit."""
    content = "\n".join(["match"] * 200)
    fs.write_file("many.txt", content, expected_hash=None)

    result = fs.grep("match", "many.txt", limit=10)
    assert result["status"] == "success"
    assert len(result["matches"]) == 10
    assert result["truncated"] is True


def test_compute_hash_deterministic(fs: FileSystem):
    """Test hash computation is deterministic."""
    hash1 = fs.compute_hash("test content")
    hash2 = fs.compute_hash("test content")
    assert hash1 == hash2
    assert hash1.startswith("sha256:")
