"""Mem0 OSS adapter backed by an embedded Qdrant collection."""
import asyncio
import hashlib
import os
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol


class MemoryBackendError(RuntimeError):
    """The long-term memory backend is unavailable or returned invalid data."""


@dataclass(frozen=True)
class BackendMemory:
    """A memory returned by the vector backend."""

    backend_id: str
    content: str
    score: float | None
    metadata: dict[str, Any]


class MemoryBackend(Protocol):
    """The narrow interface required from the long-term vector store."""

    async def add(
        self,
        *,
        logical_id: str,
        scope_key: str,
        content: str,
        metadata: dict[str, Any],
    ) -> BackendMemory: ...

    async def extract_candidates(
        self,
        *,
        scope_key: str,
        messages: list[dict[str, str]],
        metadata: dict[str, Any],
    ) -> list[BackendMemory]: ...

    async def search(
        self,
        *,
        query: str,
        scope_key: str,
        limit: int,
    ) -> list[BackendMemory]: ...

    async def find(
        self,
        *,
        scope_key: str,
        logical_id: str,
    ) -> BackendMemory | None: ...

    async def update(
        self,
        *,
        backend_id: str,
        content: str,
        metadata: dict[str, Any],
    ) -> None: ...

    async def delete(self, *, backend_id: str) -> None: ...

    async def close(self) -> None: ...


@dataclass(frozen=True)
class Mem0Config:
    """Runtime configuration for the in-process Mem0/Qdrant stack."""

    embedding_model: str
    embedding_dimensions: int
    embedding_api_key: str
    embedding_base_url: str
    llm_model: str
    llm_api_key: str
    llm_base_url: str
    qdrant_path: Path
    history_db_path: Path
    collection_name: str = "codeharness_memories"

    @property
    def embedding_fingerprint(self) -> str:
        stable = "|".join(
            (
                self.embedding_model,
                str(self.embedding_dimensions),
                self.embedding_base_url,
            )
        )
        return hashlib.sha256(stable.encode("utf-8")).hexdigest()

    @property
    def fingerprint(self) -> str:
        stable = "|".join(
            (
                self.embedding_fingerprint,
                self.llm_model,
                self.llm_base_url,
                str(self.qdrant_path),
                str(self.history_db_path),
                self.collection_name,
            )
        )
        return hashlib.sha256(stable.encode("utf-8")).hexdigest()


def _memory_item(value: Any, *, score: float | None = None) -> BackendMemory:
    if not isinstance(value, dict):
        raise MemoryBackendError("Mem0 returned an invalid memory item")
    backend_id = value.get("id")
    content = value.get("memory", value.get("data"))
    metadata = value.get("metadata")
    if not isinstance(metadata, dict):
        metadata = {}
    if not isinstance(backend_id, str) or not backend_id:
        raise MemoryBackendError("Mem0 returned a memory without an ID")
    if not isinstance(content, str) or not content.strip():
        raise MemoryBackendError("Mem0 returned a memory without content")
    item_score = value.get("score", score)
    return BackendMemory(
        backend_id=backend_id,
        content=content,
        score=float(item_score) if isinstance(item_score, (int, float)) else None,
        metadata=metadata,
    )


class Mem0MemoryAdapter:
    """Serialize access to one process-local Mem0/Qdrant instance."""

    def __init__(self, config: Mem0Config) -> None:
        self.config = config
        self._memory = None
        self._lock = threading.RLock()

    def _initialize(self):
        with self._lock:
            if self._memory is not None:
                return self._memory
            # Mem0 enables anonymous telemetry by default. CodeHarness keeps
            # project memory local unless a user explicitly configures a remote model.
            os.environ["MEM0_TELEMETRY"] = "false"
            from mem0 import Memory

            self.config.qdrant_path.mkdir(parents=True, exist_ok=True, mode=0o700)
            self.config.history_db_path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
            memory_config = {
                "vector_store": {
                    "provider": "qdrant",
                    "config": {
                        "path": str(self.config.qdrant_path),
                        "collection_name": self.config.collection_name,
                        "embedding_model_dims": self.config.embedding_dimensions,
                        "on_disk": True,
                    },
                },
                "embedder": {
                    "provider": "openai",
                    "config": {
                        "model": self.config.embedding_model,
                        "api_key": self.config.embedding_api_key,
                        "openai_base_url": self.config.embedding_base_url,
                        "embedding_dims": self.config.embedding_dimensions,
                    },
                },
                "llm": {
                    "provider": "openai",
                    "config": {
                        "model": self.config.llm_model,
                        "api_key": self.config.llm_api_key,
                        "openai_base_url": self.config.llm_base_url,
                    },
                },
                "history_db_path": str(self.config.history_db_path),
            }
            self._memory = Memory.from_config(memory_config)
            return self._memory

    @staticmethod
    def _result_items(result: Any) -> list[dict[str, Any]]:
        if isinstance(result, dict):
            values = result.get("results", [])
        else:
            values = result
        return [value for value in values or [] if isinstance(value, dict)]

    def _find_sync(self, scope_key: str, logical_id: str) -> BackendMemory | None:
        memory = self._initialize()
        result = memory.get_all(
            filters={"user_id": scope_key, "logical_id": logical_id},
            top_k=5,
        )
        for item in self._result_items(result):
            metadata = item.get("metadata")
            if not isinstance(metadata, dict):
                metadata = {}
            if metadata.get("logical_id") == logical_id:
                return _memory_item(item)
        return None

    def _add_sync(
        self,
        *,
        logical_id: str,
        scope_key: str,
        content: str,
        metadata: dict[str, Any],
    ) -> BackendMemory:
        existing = self._find_sync(scope_key, logical_id)
        if existing is not None:
            return existing
        memory = self._initialize()
        result = memory.add(
            [{"role": "user", "content": content}],
            user_id=scope_key,
            metadata={**metadata, "logical_id": logical_id},
            infer=False,
        )
        items = self._result_items(result)
        if not items:
            # A timeout can occur after persistence. Re-read before reporting failure.
            existing = self._find_sync(scope_key, logical_id)
            if existing is not None:
                return existing
            raise MemoryBackendError("Mem0 did not persist the memory")
        return _memory_item(items[0])

    def _search_sync(
        self,
        *,
        query: str,
        scope_key: str,
        limit: int,
    ) -> list[BackendMemory]:
        memory = self._initialize()
        result = memory.search(
            query,
            filters={"user_id": scope_key, "status": "verified"},
            top_k=limit,
            threshold=0.05,
        )
        return [
            _memory_item(item, score=item.get("score"))
            for item in self._result_items(result)
        ]

    def _extract_candidates_sync(
        self,
        *,
        scope_key: str,
        messages: list[dict[str, str]],
        metadata: dict[str, Any],
    ) -> list[BackendMemory]:
        memory = self._initialize()
        memory.add(
            messages,
            user_id=scope_key,
            metadata=metadata,
            infer=True,
        )
        # A provider timeout can happen after Mem0 persisted the extraction.
        # Reading back the deterministic staging scope makes retries idempotent.
        result = memory.get_all(filters={"user_id": scope_key}, top_k=100)
        return [_memory_item(item) for item in self._result_items(result)]

    def _update_sync(
        self,
        *,
        backend_id: str,
        content: str,
        metadata: dict[str, Any],
    ) -> None:
        memory = self._initialize()
        memory.update(backend_id, text=content, metadata=metadata)

    def _delete_sync(self, backend_id: str) -> None:
        memory = self._initialize()
        memory.delete(backend_id)

    async def add(
        self,
        *,
        logical_id: str,
        scope_key: str,
        content: str,
        metadata: dict[str, Any],
    ) -> BackendMemory:
        try:
            return await asyncio.to_thread(
                self._add_sync,
                logical_id=logical_id,
                scope_key=scope_key,
                content=content,
                metadata=metadata,
            )
        except MemoryBackendError:
            raise
        except Exception as error:
            raise MemoryBackendError(f"Failed to write memory: {error}") from error

    async def search(
        self,
        *,
        query: str,
        scope_key: str,
        limit: int,
    ) -> list[BackendMemory]:
        try:
            return await asyncio.to_thread(
                self._search_sync,
                query=query,
                scope_key=scope_key,
                limit=limit,
            )
        except MemoryBackendError:
            raise
        except Exception as error:
            raise MemoryBackendError(f"Failed to search memory: {error}") from error

    async def extract_candidates(
        self,
        *,
        scope_key: str,
        messages: list[dict[str, str]],
        metadata: dict[str, Any],
    ) -> list[BackendMemory]:
        try:
            return await asyncio.to_thread(
                self._extract_candidates_sync,
                scope_key=scope_key,
                messages=messages,
                metadata=metadata,
            )
        except MemoryBackendError:
            raise
        except Exception as error:
            raise MemoryBackendError(f"Failed to extract memories: {error}") from error

    async def find(
        self,
        *,
        scope_key: str,
        logical_id: str,
    ) -> BackendMemory | None:
        try:
            return await asyncio.to_thread(
                self._find_sync,
                scope_key,
                logical_id,
            )
        except MemoryBackendError:
            raise
        except Exception as error:
            raise MemoryBackendError(f"Failed to inspect memory: {error}") from error

    async def update(
        self,
        *,
        backend_id: str,
        content: str,
        metadata: dict[str, Any],
    ) -> None:
        try:
            await asyncio.to_thread(
                self._update_sync,
                backend_id=backend_id,
                content=content,
                metadata=metadata,
            )
        except MemoryBackendError:
            raise
        except Exception as error:
            raise MemoryBackendError(f"Failed to update memory: {error}") from error

    async def delete(self, *, backend_id: str) -> None:
        try:
            await asyncio.to_thread(self._delete_sync, backend_id)
        except ValueError as error:
            if "not found" in str(error).lower():
                return
            raise MemoryBackendError(f"Failed to delete memory: {error}") from error
        except MemoryBackendError:
            raise
        except Exception as error:
            raise MemoryBackendError(f"Failed to delete memory: {error}") from error

    async def close(self) -> None:
        with self._lock:
            if self._memory is not None:
                await asyncio.to_thread(self._memory.close)
                self._memory = None


_ADAPTERS: dict[str, Mem0MemoryAdapter] = {}
_ADAPTERS_LOCK = threading.Lock()


def get_mem0_adapter(config: Mem0Config) -> Mem0MemoryAdapter:
    """Return one process-local adapter for a stable Mem0 configuration."""
    with _ADAPTERS_LOCK:
        adapter = _ADAPTERS.get(config.fingerprint)
        if adapter is None:
            adapter = Mem0MemoryAdapter(config)
            _ADAPTERS[config.fingerprint] = adapter
        return adapter


async def close_mem0_adapters() -> None:
    """Close all cached Mem0 instances during application shutdown."""
    with _ADAPTERS_LOCK:
        adapters = list(_ADAPTERS.values())
        _ADAPTERS.clear()
    for adapter in adapters:
        await adapter.close()
