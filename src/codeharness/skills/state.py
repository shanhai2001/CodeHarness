"""Small atomic state store for Skill policy, trust and import ownership."""
import json
import os
import tempfile
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

try:
    import fcntl
except ImportError:  # pragma: no cover - Windows fallback
    fcntl = None


class SkillStateError(RuntimeError):
    """The local Skill state cannot be read or updated safely."""


class SkillStateStore:
    """Persist a few Skill records without introducing a database table."""

    def __init__(self, data_dir: Path) -> None:
        self.data_dir = data_dir.expanduser().resolve()
        self.path = self.data_dir / "skills.json"
        self.lock_path = self.data_dir / "skills.lock"
        self._thread_lock = threading.RLock()

    def _empty(self) -> dict[str, Any]:
        return {"version": 1, "skills": {}, "imports": {}}

    @contextmanager
    def _locked(self) -> Iterator[None]:
        self.data_dir.mkdir(parents=True, exist_ok=True)
        with self._thread_lock:
            descriptor = os.open(self.lock_path, os.O_CREAT | os.O_RDWR, 0o600)
            try:
                if fcntl is not None:
                    fcntl.flock(descriptor, fcntl.LOCK_EX)
                yield
            finally:
                if fcntl is not None:
                    fcntl.flock(descriptor, fcntl.LOCK_UN)
                os.close(descriptor)

    def _read_unlocked(self) -> dict[str, Any]:
        if not self.path.exists():
            return self._empty()
        try:
            value = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as error:
            raise SkillStateError(f"Skill 状态文件损坏或无法读取: {error}") from error
        if not isinstance(value, dict):
            raise SkillStateError("Skill 状态文件格式无效")
        value.setdefault("version", 1)
        value.setdefault("skills", {})
        value.setdefault("imports", {})
        if not isinstance(value["skills"], dict) or not isinstance(value["imports"], dict):
            raise SkillStateError("Skill 状态文件格式无效")
        return value

    def _write_unlocked(self, value: dict[str, Any]) -> None:
        self.data_dir.mkdir(parents=True, exist_ok=True)
        descriptor, temporary = tempfile.mkstemp(
            dir=self.data_dir,
            prefix=".skills-",
            suffix=".json.tmp",
        )
        try:
            with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
                json.dump(value, handle, ensure_ascii=False, indent=2, sort_keys=True)
                handle.write("\n")
                handle.flush()
                os.fsync(handle.fileno())
            os.chmod(temporary, 0o600)
            os.replace(temporary, self.path)
        except BaseException:
            try:
                os.unlink(temporary)
            except OSError:
                pass
            raise

    def read(self) -> dict[str, Any]:
        with self._locked():
            return self._read_unlocked()

    def skill(self, skill_id: str) -> dict[str, Any]:
        value = self.read()["skills"].get(skill_id, {})
        return value if isinstance(value, dict) else {}

    def imported(self, skill_id: str) -> dict[str, Any] | None:
        value = self.read()["imports"].get(skill_id)
        return value if isinstance(value, dict) else None

    def set_skill(self, skill_id: str, **values: Any) -> None:
        with self._locked():
            state = self._read_unlocked()
            current = state["skills"].get(skill_id, {})
            if not isinstance(current, dict):
                current = {}
            current.update(values)
            state["skills"][skill_id] = current
            self._write_unlocked(state)

    def set_import(self, skill_id: str, **values: Any) -> None:
        with self._locked():
            state = self._read_unlocked()
            current = state["imports"].get(skill_id, {})
            if not isinstance(current, dict):
                current = {}
            current.update(values)
            state["imports"][skill_id] = current
            self._write_unlocked(state)

    def remove_import(self, skill_id: str) -> None:
        with self._locked():
            state = self._read_unlocked()
            state["imports"].pop(skill_id, None)
            state["skills"].pop(skill_id, None)
            self._write_unlocked(state)
