"""Domain models for Agent Skills."""
from dataclasses import dataclass, field
from enum import StrEnum
from pathlib import Path
from typing import Any, Literal


class SkillScope(StrEnum):
    """Where a Skill is discovered."""

    GLOBAL = "global"
    PROJECT = "project"


class InvocationPolicy(StrEnum):
    """How a Skill may be selected."""

    AUTO = "auto"
    MANUAL = "manual"
    DISABLED = "disabled"


SkillInvocation = Literal["manual", "auto"]


@dataclass(frozen=True)
class ParsedSkill:
    """A validated SKILL.md and its bounded resource inventory."""

    name: str
    description: str
    content: str
    frontmatter: dict[str, Any]
    metadata: dict[str, str]
    license: str | None
    compatibility: str | None
    version: str | None
    allowed_tools: tuple[str, ...]
    disable_model_invocation: bool
    content_hash: str
    directory_hash: str
    resources: tuple[str, ...]


@dataclass(frozen=True)
class SkillRecord:
    """A discovered Skill plus user policy and trust state."""

    id: str
    name: str
    description: str
    directory: Path
    scope: SkillScope
    workspace_id: str | None
    source_root: Path
    policy: InvocationPolicy
    configured_policy: InvocationPolicy
    trusted: bool
    managed: bool
    effective: bool
    version: str | None = None
    license: str | None = None
    compatibility: str | None = None
    metadata: dict[str, str] = field(default_factory=dict)
    frontmatter: dict[str, Any] = field(default_factory=dict)
    allowed_tools: tuple[str, ...] = ()
    content: str = ""
    resources: tuple[str, ...] = ()
    content_hash: str = ""
    directory_hash: str = ""
    error: str | None = None
    shadowed_by_id: str | None = None
    shadowed_reason: str | None = None
    issues: tuple[str, ...] = ()

    @property
    def selectable(self) -> bool:
        return (
            self.effective
            and self.error is None
            and self.trusted
            and self.policy is not InvocationPolicy.DISABLED
        )


@dataclass(frozen=True)
class ActivatedSkill:
    """A Skill loaded for the current run."""

    skill_id: str
    name: str
    content_hash: str
    content_snapshot: str
    base_directory: str
    invocation: SkillInvocation

    def as_state(self) -> dict[str, str]:
        return {
            "skill_id": self.skill_id,
            "name": self.name,
            "content_hash": self.content_hash,
            "content_snapshot": self.content_snapshot,
            "base_directory": self.base_directory,
            "invocation": self.invocation,
        }


@dataclass(frozen=True)
class SkillActivationResult:
    """Content returned when a Skill is loaded."""

    skill_id: str
    name: str
    base_directory: Path
    content: str
    resources: tuple[str, ...]
    content_hash: str
