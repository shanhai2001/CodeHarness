"""Regression tests for repository type annotations."""
from __future__ import annotations

from codeharness.context.memory import MemoryService
from codeharness.infrastructure.repositories import session as session_repository


def test_session_repository_annotations_are_not_evaluated_in_class_scope() -> None:
    """The list() method must not shadow the built-in list in later annotations."""
    annotation = session_repository.SessionRepositoryProtocol.search.__annotations__["return"]

    assert isinstance(annotation, str)
    assert annotation == "list[Session]"


def test_memory_service_annotations_are_not_evaluated_in_class_scope() -> None:
    """The list() method must not shadow built-in generics in later annotations."""
    annotation = MemoryService.search.__annotations__["return"]

    assert isinstance(annotation, str)
    assert annotation == "list[tuple[Memory, float | None]]"
