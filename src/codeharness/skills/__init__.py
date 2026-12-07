"""Skill system for reusable task templates and Agent Skills."""
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel, Field, ValidationError, field_validator


class SkillInput(BaseModel):
    """Input parameter definition for a skill."""

    name: str
    type: str
    required: bool = True
    description: str | None = None
    default: Any = None


class SkillExample(BaseModel):
    """Example usage of a skill."""

    input: dict[str, Any]
    expected: str


class SkillDefinition(BaseModel):
    """Skill definition from YAML."""

    name: str = Field(..., min_length=1, max_length=100)
    description: str = Field(..., min_length=1)
    version: str = Field(..., pattern=r'^\d+\.\d+(\.\d+)?$')
    inputs: list[SkillInput] = Field(default_factory=list)
    instructions: str = Field(..., min_length=1)
    tools: list[str] = Field(default_factory=list)
    examples: list[SkillExample] = Field(default_factory=list)

    @field_validator('version', mode='before')
    @classmethod
    def convert_version_to_string(cls, v):
        """Convert numeric version to string."""
        if isinstance(v, (int, float)):
            return str(v)
        return v

    model_config = {
        "str_strip_whitespace": True,
    }


@dataclass
class Skill:
    """Loaded skill ready for execution."""

    definition: SkillDefinition
    file_path: Path | None = None

    @property
    def name(self) -> str:
        """Get skill name."""
        return self.definition.name

    @property
    def version(self) -> str:
        """Get skill version."""
        return self.definition.version

    def validate_inputs(self, inputs: dict[str, Any]) -> dict[str, Any]:
        """
        Validate provided inputs against skill definition.

        Args:
            inputs: Input values provided by user

        Returns:
            Validated inputs with defaults applied

        Raises:
            ValueError: If required inputs missing or invalid
        """
        validated = {}

        for param in self.definition.inputs:
            if param.name in inputs:
                value = inputs[param.name]
                valid = False
                if param.type in {"string", "text"}:
                    valid = isinstance(value, str)
                elif param.type == "integer":
                    valid = isinstance(value, int) and not isinstance(value, bool)
                elif param.type == "number":
                    valid = isinstance(value, (int, float)) and not isinstance(value, bool)
                elif param.type == "boolean":
                    valid = isinstance(value, bool)
                elif param.type == "list[string]":
                    valid = isinstance(value, list) and all(isinstance(item, str) for item in value)
                elif param.type == "object":
                    valid = isinstance(value, dict)
                else:
                    raise ValueError(f"Unsupported input type for {param.name}: {param.type}")
                if not valid:
                    raise ValueError(
                        f"Invalid input type for {param.name}: expected {param.type}"
                    )
                validated[param.name] = value
            elif param.required and param.default is None:
                raise ValueError(f"Required input missing: {param.name}")
            elif param.default is not None:
                validated[param.name] = param.default

        return validated

    def build_prompt(self, inputs: dict[str, Any]) -> str:
        """Validate inputs and produce the final task prompt."""
        validated = self.validate_inputs(inputs)
        return self.render_instructions(validated)

    def render_instructions(self, inputs: dict[str, Any]) -> str:
        """
        Render instruction template with input values.

        Args:
            inputs: Input values to substitute

        Returns:
            Rendered instructions
        """
        instructions = self.definition.instructions

        # Simple Jinja2-style template substitution
        for key, value in inputs.items():
            placeholder = f"{{{{{key}}}}}"
            instructions = instructions.replace(placeholder, str(value))

        return instructions


class SkillLoader:
    """Load skills from YAML files."""

    @staticmethod
    def load_from_file(file_path: Path) -> Skill:
        """
        Load skill from YAML file.

        Args:
            file_path: Path to skill YAML file

        Returns:
            Loaded skill

        Raises:
            FileNotFoundError: If file doesn't exist
            ValueError: If YAML is invalid or doesn't match schema
        """
        if not file_path.exists():
            raise FileNotFoundError(f"Skill file not found: {file_path}")

        try:
            with open(file_path, 'r', encoding='utf-8') as f:
                data = yaml.safe_load(f)
        except yaml.YAMLError as e:
            raise ValueError(f"Invalid YAML: {e}")

        if not isinstance(data, dict):
            raise ValueError("Skill YAML must contain a dictionary")

        try:
            definition = SkillDefinition(**data)
        except ValidationError as e:
            raise ValueError(f"Invalid skill definition: {e}")

        return Skill(definition=definition, file_path=file_path)

    @staticmethod
    def load_from_directory(directory: Path) -> list[Skill]:
        """
        Load all skills from a directory.

        Args:
            directory: Directory containing skill YAML files

        Returns:
            List of loaded skills
        """
        if not directory.exists() or not directory.is_dir():
            return []

        skills = []
        for file_path in directory.glob("*.yaml"):
            try:
                skill = SkillLoader.load_from_file(file_path)
                skills.append(skill)
            except (FileNotFoundError, ValueError) as e:
                # Skip invalid skills, could log warning
                continue

        for file_path in directory.glob("*.yml"):
            try:
                skill = SkillLoader.load_from_file(file_path)
                skills.append(skill)
            except (FileNotFoundError, ValueError) as e:
                continue

        return skills


class SkillRegistry:
    """Registry for managing skills."""

    def __init__(self):
        """Initialize empty registry."""
        self._skills: dict[str, Skill] = {}

    def register(self, skill: Skill) -> None:
        """
        Register a skill.

        Args:
            skill: Skill to register

        Raises:
            ValueError: If skill name already registered
        """
        if skill.name in self._skills:
            raise ValueError(f"Skill already registered: {skill.name}")

        self._skills[skill.name] = skill

    def get(self, name: str) -> Skill | None:
        """
        Get skill by name.

        Args:
            name: Skill name

        Returns:
            Skill if found, None otherwise
        """
        return self._skills.get(name)

    def list_skills(self) -> list[Skill]:
        """
        List all registered skills.

        Returns:
            List of skills
        """
        return list(self._skills.values())

    def load_from_paths(self, paths: list[Path]) -> int:
        """
        Load skills from multiple directories.

        Args:
            paths: List of directories to scan

        Returns:
            Number of skills loaded
        """
        count = 0
        for path in paths:
            skills = SkillLoader.load_from_directory(path)
            for skill in skills:
                try:
                    self.register(skill)
                    count += 1
                except ValueError:
                    # Skip duplicate skills
                    pass

        return count


# Agent Skills integration. The classes above are retained for compatibility
# with the earlier YAML task-template loader.
from codeharness.skills.importer import (  # noqa: E402
    ImportCandidate,
    ImportResult,
    SkillImporter,
)
from codeharness.skills.models import (  # noqa: E402
    ActivatedSkill,
    InvocationPolicy,
    ParsedSkill,
    SkillActivationResult,
    SkillRecord,
    SkillScope,
)
from codeharness.skills.parser import (  # noqa: E402
    SkillParseError,
    parse_skill_directory,
    read_skill_resource,
)
from codeharness.skills.registry import (  # noqa: E402
    DiscoveryRoot,
)
from codeharness.skills.registry import (  # noqa: E402
    SkillRegistry as AgentSkillRegistry,
)
from codeharness.skills.service import (  # noqa: E402
    SkillError,
    SkillManager,
    SkillService,
)
from codeharness.skills.state import SkillStateError, SkillStateStore  # noqa: E402
from codeharness.skills.tools import LoadSkillTool  # noqa: E402

__all__ = [
    "ActivatedSkill",
    "AgentSkillRegistry",
    "DiscoveryRoot",
    "ImportCandidate",
    "ImportResult",
    "InvocationPolicy",
    "LoadSkillTool",
    "ParsedSkill",
    "Skill",
    "SkillActivationResult",
    "SkillDefinition",
    "SkillError",
    "SkillExample",
    "SkillImporter",
    "SkillInput",
    "SkillLoader",
    "SkillManager",
    "SkillParseError",
    "SkillRecord",
    "SkillRegistry",
    "SkillScope",
    "SkillService",
    "SkillStateError",
    "SkillStateStore",
    "parse_skill_directory",
    "read_skill_resource",
]
