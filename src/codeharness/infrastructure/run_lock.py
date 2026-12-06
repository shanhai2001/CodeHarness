"""Cross-process lock for operations that advance one agent run."""
import os
from pathlib import Path

try:
    import fcntl
except ImportError:  # pragma: no cover - exercised on Windows
    fcntl = None
    import msvcrt


class RunLock:
    """Hold a non-blocking exclusive lock for one run."""

    def __init__(self, lock_dir: Path, run_id: str) -> None:
        self.lock_dir = lock_dir
        self.run_id = run_id
        self._fd: int | None = None

    def acquire(self) -> bool:
        self.lock_dir.mkdir(parents=True, exist_ok=True)
        self._fd = os.open(self.lock_dir / f"{self.run_id}.lock", os.O_CREAT | os.O_RDWR, 0o600)
        try:
            if fcntl:
                fcntl.flock(self._fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            else:  # pragma: no cover - exercised on Windows
                if os.fstat(self._fd).st_size == 0:
                    os.write(self._fd, b"0")
                os.lseek(self._fd, 0, os.SEEK_SET)
                msvcrt.locking(self._fd, msvcrt.LK_NBLCK, 1)
        except (BlockingIOError, OSError):
            os.close(self._fd)
            self._fd = None
            return False
        return True

    def release(self) -> None:
        if self._fd is None:
            return
        try:
            if fcntl:
                fcntl.flock(self._fd, fcntl.LOCK_UN)
            else:  # pragma: no cover - exercised on Windows
                os.lseek(self._fd, 0, os.SEEK_SET)
                msvcrt.locking(self._fd, msvcrt.LK_UNLCK, 1)
        finally:
            os.close(self._fd)
            self._fd = None

    def __enter__(self) -> "RunLock":
        if not self.acquire():
            raise RuntimeError(f"Run is already being advanced: {self.run_id}")
        return self

    def __exit__(self, exc_type, exc_value, traceback) -> None:
        self.release()
