"""File system operations with security checks."""
import hashlib
from collections.abc import Callable
from pathlib import Path
from typing import Protocol


class SecurityError(Exception):
    """Security violation in file operations."""

    pass


class FileSystemProtocol(Protocol):
    """Protocol for file system operations."""

    def validate_path(self, path: str) -> Path:
        """Validate and resolve path within workspace."""
        ...

    def read_file(self, path: str, offset: int = 0, limit: int = 200) -> dict:
        """Read file content with line numbers."""
        ...

    def write_file(self, path: str, content: str, expected_hash: str | None = None) -> dict:
        """Write file with version checking."""
        ...

    def list_files(self, path: str = ".", limit: int = 200) -> dict:
        """List directory contents."""
        ...


class FileSystem:
    """File system operations within a workspace."""

    def __init__(
        self,
        root_path: Path,
        *,
        skill_resource_reader: Callable[[str, str], dict] | None = None,
    ) -> None:
        """
        Initialize file system.

        Args:
            root_path: Root directory for all operations (must be absolute)
        """
        self.root_path = root_path.resolve()
        if not self.root_path.exists():
            raise ValueError(f"Root path does not exist: {self.root_path}")
        if not self.root_path.is_dir():
            raise ValueError(f"Root path is not a directory: {self.root_path}")
        self.skill_resource_reader = skill_resource_reader

    @staticmethod
    def _skill_resource_path(path: str) -> tuple[str, str] | None:
        if not path.startswith("skill://"):
            return None
        rest = path[len("skill://") :]
        name, separator, relative = rest.partition("/")
        if not separator or not name or not relative:
            raise SecurityError("Skill resource path must be skill://<name>/<relative-path>")
        return name, relative

    def validate_path(self, path: str) -> Path:
        """
        Validate path is within workspace and safe to access.

        Args:
            path: Relative or absolute path

        Returns:
            Resolved absolute path

        Raises:
            SecurityError: If path is outside workspace or follows external symlink
        """
        # Convert to absolute path
        if Path(path).is_absolute():
            full_path = Path(path).resolve()
        else:
            full_path = (self.root_path / path).resolve()

        # Check if path is within workspace
        try:
            full_path.relative_to(self.root_path)
        except ValueError:
            raise SecurityError(f"Path outside workspace: {path}")

        # Check for symlinks pointing outside workspace
        if full_path.is_symlink():
            target = full_path.readlink()
            if target.is_absolute():
                resolved_target = target.resolve()
            else:
                resolved_target = (full_path.parent / target).resolve()

            try:
                resolved_target.relative_to(self.root_path)
            except ValueError:
                raise SecurityError(f"Symlink points outside workspace: {path}")

        return full_path

    def compute_hash(self, content: str) -> str:
        """
        Compute SHA256 hash of content.

        Args:
            content: File content

        Returns:
            Hash in format "sha256:..."
        """
        hash_obj = hashlib.sha256(content.encode("utf-8"))
        return f"sha256:{hash_obj.hexdigest()}"

    def read_file(self, path: str, offset: int = 0, limit: int = 200) -> dict:
        """
        Read file content with line numbers.

        Args:
            path: File path relative to workspace
            offset: Starting line number (0-indexed)
            limit: Maximum number of lines to read

        Returns:
            Dict with status, content, hash, total_lines, truncated
        """
        skill_path = self._skill_resource_path(path)
        if skill_path is not None:
            if self.skill_resource_reader is None:
                return {"status": "error", "error": "Skill resources are unavailable"}
            try:
                resource = self.skill_resource_reader(*skill_path)
            except Exception as error:
                return {"status": "error", "error": str(error)}
            content = str(resource.get("content", ""))
            lines = content.splitlines()
            total_lines = len(lines)
            selected_lines = lines[offset : offset + limit]
            truncated = offset + limit < total_lines
            return {
                "status": "success",
                "content": "\n".join(
                    f"{index + offset + 1:6d}\t{line}"
                    for index, line in enumerate(selected_lines)
                ),
                "hash": resource.get("hash", ""),
                "total_lines": total_lines,
                "truncated": truncated,
            }

        full_path = self.validate_path(path)

        if not full_path.exists():
            return {"status": "error", "error": f"File not found: {path}"}

        if not full_path.is_file():
            return {"status": "error", "error": f"Not a file: {path}"}

        try:
            content = full_path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            return {"status": "error", "error": f"File is not text: {path}"}

        lines = content.splitlines()
        total_lines = len(lines)

        # Apply offset and limit
        selected_lines = lines[offset : offset + limit]
        truncated = offset + limit < total_lines

        # Format with line numbers (1-indexed for display)
        formatted_lines = [
            f"{i + offset + 1:6d}\t{line}" for i, line in enumerate(selected_lines)
        ]
        formatted_content = "\n".join(formatted_lines)

        return {
            "status": "success",
            "content": formatted_content,
            "hash": self.compute_hash(content),
            "total_lines": total_lines,
            "truncated": truncated,
        }

    def write_file(self, path: str, content: str, expected_hash: str | None = None) -> dict:
        """
        Write file with version checking.

        Args:
            path: File path relative to workspace
            content: File content to write
            expected_hash: Expected current hash (None for new file)

        Returns:
            Dict with status and new hash
        """
        full_path = self.validate_path(path)

        # Check expected_hash
        if expected_hash is None:
            # Creating new file
            if full_path.exists():
                return {
                    "status": "error",
                    "error": f"File already exists: {path}. Use expected_hash to overwrite.",
                }
        else:
            # Updating existing file
            if not full_path.exists():
                return {
                    "status": "error",
                    "error": f"File does not exist: {path}. Use expected_hash=null to create.",
                }

            # Verify current hash
            current_content = full_path.read_text(encoding="utf-8")
            current_hash = self.compute_hash(current_content)
            if current_hash != expected_hash:
                return {
                    "status": "error",
                    "error": f"Hash mismatch: expected {expected_hash}, found {current_hash}",
                }

        # Write atomically
        full_path.parent.mkdir(parents=True, exist_ok=True)
        temp_path = full_path.with_suffix(full_path.suffix + ".tmp")
        try:
            temp_path.write_text(content, encoding="utf-8")
            temp_path.replace(full_path)
        except Exception as e:
            if temp_path.exists():
                temp_path.unlink()
            return {"status": "error", "error": f"Write failed: {e}"}

        new_hash = self.compute_hash(content)
        return {"status": "success", "hash": new_hash}

    def list_files(self, path: str = ".", limit: int = 200) -> dict:
        """
        List directory contents.

        Args:
            path: Directory path relative to workspace
            limit: Maximum number of entries to return

        Returns:
            Dict with status, entries, truncated
        """
        full_path = self.validate_path(path)

        if not full_path.exists():
            return {"status": "error", "error": f"Path not found: {path}"}

        if not full_path.is_dir():
            return {"status": "error", "error": f"Not a directory: {path}"}

        try:
            entries = []
            for item in sorted(full_path.iterdir(), key=lambda p: (not p.is_dir(), p.name)):
                if len(entries) >= limit:
                    break

                entry = {"name": item.name, "type": "directory" if item.is_dir() else "file"}

                if item.is_file():
                    entry["size"] = item.stat().st_size

                entries.append(entry)

            truncated = len(list(full_path.iterdir())) > limit

            return {"status": "success", "entries": entries, "truncated": truncated}
        except Exception as e:
            return {"status": "error", "error": f"List failed: {e}"}

    def edit_file(
        self, path: str, old_text: str, new_text: str, expected_hash: str
    ) -> dict:
        """
        Edit file by replacing old_text with new_text.

        Args:
            path: File path relative to workspace
            old_text: Text to replace (must match exactly once)
            new_text: Replacement text
            expected_hash: Expected current file hash

        Returns:
            Dict with status and new hash
        """
        full_path = self.validate_path(path)

        if not full_path.exists():
            return {"status": "error", "error": f"File not found: {path}"}

        # Read and verify hash
        current_content = full_path.read_text(encoding="utf-8")
        current_hash = self.compute_hash(current_content)
        if current_hash != expected_hash:
            return {
                "status": "error",
                "error": f"Hash mismatch: expected {expected_hash}, found {current_hash}",
            }

        # Find old_text
        count = current_content.count(old_text)
        if count == 0:
            return {"status": "error", "error": f"Text not found: {old_text[:50]}..."}
        if count > 1:
            return {
                "status": "error",
                "error": f"Text found {count} times, must be unique: {old_text[:50]}...",
            }

        # Replace
        new_content = current_content.replace(old_text, new_text, 1)

        # Write atomically
        return self.write_file(path, new_content, expected_hash)

    def grep(self, query: str, path: str = ".", limit: int = 100) -> dict:
        """
        Search for text in files.

        Args:
            query: Text to search for (literal string)
            path: Directory or file path to search
            limit: Maximum number of matches to return

        Returns:
            Dict with status, matches, truncated
        """
        full_path = self.validate_path(path)

        if not full_path.exists():
            return {"status": "error", "error": f"Path not found: {path}"}

        matches = []

        def search_file(file_path: Path) -> None:
            """Search a single file."""
            try:
                content = file_path.read_text(encoding="utf-8")
                for line_num, line in enumerate(content.splitlines(), start=1):
                    if query in line:
                        relative_path = file_path.relative_to(self.root_path)
                        matches.append(
                            {"file": str(relative_path), "line": line_num, "text": line}
                        )
                        if len(matches) >= limit:
                            return
            except (UnicodeDecodeError, PermissionError):
                # Skip binary files and permission errors
                pass

        if full_path.is_file():
            search_file(full_path)
        else:
            # Recursively search directory
            for file_path in full_path.rglob("*"):
                if file_path.is_file():
                    search_file(file_path)
                    if len(matches) >= limit:
                        break

        return {"status": "success", "matches": matches, "truncated": len(matches) >= limit}
