"""Tests for tools and tool registry."""
from pathlib import Path

import pytest

from codeharness.workspace.builtin_tools import (
    EditFileTool,
    GrepTool,
    ListFilesTool,
    ReadFileTool,
    WriteFileTool,
    create_builtin_tools,
)
from codeharness.workspace.filesystem import FileSystem
from codeharness.workspace.tools import ToolRegistry


@pytest.fixture
def fs(tmp_path: Path):
    """Create file system instance."""
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    return FileSystem(workspace)


@pytest.fixture
def registry():
    """Create tool registry."""
    return ToolRegistry()


def test_tool_registry_register(registry: ToolRegistry, fs: FileSystem):
    """Test registering a tool."""
    tool = ReadFileTool(fs)
    registry.register(tool)

    assert registry.has_tool("read_file")
    assert registry.get("read_file") is tool


def test_tool_registry_duplicate_raises(registry: ToolRegistry, fs: FileSystem):
    """Test registering duplicate tool raises error."""
    tool = ReadFileTool(fs)
    registry.register(tool)

    with pytest.raises(ValueError, match="already registered"):
        registry.register(tool)


def test_tool_registry_list_tools(registry: ToolRegistry, fs: FileSystem):
    """Test listing tool definitions."""
    tool = ReadFileTool(fs)
    registry.register(tool)

    definitions = registry.list_tools()
    assert len(definitions) == 1
    assert definitions[0].name == "read_file"
    assert definitions[0].description == tool.description
    assert definitions[0].parameters == tool.parameters


def test_read_file_tool(fs: FileSystem):
    """Test ReadFileTool execution."""
    # Create test file
    test_path = fs.root_path / "test.txt"
    test_path.write_text("line 1\nline 2\n")

    tool = ReadFileTool(fs)
    result = tool.execute({"path": "test.txt"}, {})

    assert result.status == "success"
    assert result.content["total_lines"] == 2
    assert "line 1" in result.content["content"]


def test_read_file_tool_not_found(fs: FileSystem):
    """Test ReadFileTool with non-existent file."""
    tool = ReadFileTool(fs)
    result = tool.execute({"path": "nonexistent.txt"}, {})

    assert result.status == "error"
    assert "not found" in result.error.lower()


def test_write_file_tool_create(fs: FileSystem):
    """Test WriteFileTool creates new file."""
    tool = WriteFileTool(fs)
    result = tool.execute(
        {"path": "new.txt", "content": "hello", "expected_hash": None}, {}
    )

    assert result.status == "success"
    assert "hash" in result.content

    # Verify file exists
    assert (fs.root_path / "new.txt").exists()


def test_write_file_tool_overwrite(fs: FileSystem):
    """Test WriteFileTool overwrites with correct hash."""
    # Create initial file
    test_path = fs.root_path / "test.txt"
    test_path.write_text("old content")
    old_hash = fs.compute_hash("old content")

    tool = WriteFileTool(fs)
    result = tool.execute(
        {"path": "test.txt", "content": "new content", "expected_hash": old_hash}, {}
    )

    assert result.status == "success"
    assert test_path.read_text() == "new content"


def test_write_file_tool_hash_mismatch(fs: FileSystem):
    """Test WriteFileTool rejects wrong hash."""
    test_path = fs.root_path / "test.txt"
    test_path.write_text("content")

    tool = WriteFileTool(fs)
    result = tool.execute(
        {"path": "test.txt", "content": "new", "expected_hash": "sha256:wrong"}, {}
    )

    assert result.status == "error"
    assert "mismatch" in result.error.lower()


def test_edit_file_tool(fs: FileSystem):
    """Test EditFileTool execution."""
    # Create test file
    test_path = fs.root_path / "test.txt"
    content = "line 1\nline 2\nline 3\n"
    test_path.write_text(content)
    file_hash = fs.compute_hash(content)

    tool = EditFileTool(fs)
    result = tool.execute(
        {
            "path": "test.txt",
            "old_text": "line 2",
            "new_text": "LINE TWO",
            "expected_hash": file_hash,
        },
        {},
    )

    assert result.status == "success"
    new_content = test_path.read_text()
    assert "LINE TWO" in new_content
    assert "line 2" not in new_content


def test_edit_file_tool_not_found(fs: FileSystem):
    """Test EditFileTool with text not found."""
    test_path = fs.root_path / "test.txt"
    content = "line 1\n"
    test_path.write_text(content)
    file_hash = fs.compute_hash(content)

    tool = EditFileTool(fs)
    result = tool.execute(
        {
            "path": "test.txt",
            "old_text": "nonexistent",
            "new_text": "new",
            "expected_hash": file_hash,
        },
        {},
    )

    assert result.status == "error"
    assert "not found" in result.error.lower()


def test_list_files_tool(fs: FileSystem):
    """Test ListFilesTool execution."""
    # Create some files
    (fs.root_path / "file1.txt").write_text("content1")
    (fs.root_path / "file2.txt").write_text("content2")
    (fs.root_path / "subdir").mkdir()

    tool = ListFilesTool(fs)
    result = tool.execute({"path": "."}, {})

    assert result.status == "success"
    entries = result.content["entries"]
    names = [e["name"] for e in entries]
    assert "file1.txt" in names
    assert "file2.txt" in names
    assert "subdir" in names


def test_grep_tool(fs: FileSystem):
    """Test GrepTool execution."""
    (fs.root_path / "file1.txt").write_text("hello world\nfoo bar\n")
    (fs.root_path / "file2.txt").write_text("hello there\n")

    tool = GrepTool(fs)
    result = tool.execute({"query": "hello", "path": "."}, {})

    assert result.status == "success"
    matches = result.content["matches"]
    assert len(matches) == 2

    files = [m["file"] for m in matches]
    assert "file1.txt" in files
    assert "file2.txt" in files


def test_grep_tool_no_matches(fs: FileSystem):
    """Test GrepTool with no matches."""
    (fs.root_path / "file.txt").write_text("content")

    tool = GrepTool(fs)
    result = tool.execute({"query": "nonexistent", "path": "."}, {})

    assert result.status == "success"
    assert len(result.content["matches"]) == 0


def test_create_builtin_tools(fs: FileSystem):
    """Test creating all built-in tools."""
    tools = create_builtin_tools(fs)

    assert len(tools) == 5
    tool_names = [t.name for t in tools]
    assert "read_file" in tool_names
    assert "write_file" in tool_names
    assert "edit_file" in tool_names
    assert "list_files" in tool_names
    assert "grep" in tool_names


def test_builtin_tools_can_be_registered(fs: FileSystem):
    """Test built-in tools can be registered."""
    registry = ToolRegistry()
    tools = create_builtin_tools(fs)

    for tool in tools:
        registry.register(tool)

    assert len(registry.tool_names()) == 5
    definitions = registry.list_tools()
    assert len(definitions) == 5
