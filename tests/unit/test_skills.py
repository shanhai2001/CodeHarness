"""Tests for skill system."""
import pytest
from pathlib import Path
from pydantic import ValidationError

from codeharness.skills import (
    Skill,
    SkillDefinition,
    SkillInput,
    SkillLoader,
    SkillRegistry,
)


def test_skill_definition_valid():
    """Test valid skill definition."""
    definition = SkillDefinition(
        name="test-skill",
        description="A test skill",
        version="1.0.0",
        instructions="Do something with {{input}}",
        tools=["read_file"],
    )

    assert definition.name == "test-skill"
    assert definition.version == "1.0.0"
    assert len(definition.tools) == 1


def test_skill_definition_validation():
    """Test skill definition validation."""
    # Missing required fields
    with pytest.raises(ValidationError):
        SkillDefinition(name="test")

    # Invalid version format
    with pytest.raises(ValidationError):
        SkillDefinition(
            name="test",
            description="Test",
            version="invalid",
            instructions="Test",
        )


def test_skill_input_validation():
    """Test skill input parameter validation."""
    skill = Skill(
        definition=SkillDefinition(
            name="test",
            description="Test",
            version="1.0",
            instructions="Test {{file}}",
            inputs=[
                SkillInput(name="file", type="string", required=True),
                SkillInput(name="optional", type="string", required=False, default="default"),
            ],
        )
    )

    # Valid inputs
    validated = skill.validate_inputs({"file": "test.py"})
    assert validated["file"] == "test.py"
    assert validated["optional"] == "default"

    # Missing required input
    with pytest.raises(ValueError, match="Required input missing"):
        skill.validate_inputs({})


def test_skill_render_instructions():
    """Test instruction template rendering."""
    skill = Skill(
        definition=SkillDefinition(
            name="test",
            description="Test",
            version="1.0",
            instructions="Review {{file}} for {{issues}}",
        )
    )

    rendered = skill.render_instructions({
        "file": "main.py",
        "issues": "bugs",
    })

    assert rendered == "Review main.py for bugs"


def test_skill_loader_from_file(tmp_path):
    """Test loading skill from YAML file."""
    skill_file = tmp_path / "test-skill.yaml"
    skill_file.write_text("""
name: code-review
description: Review code for issues
version: 1.0.0
instructions: |
  Review the following files:
  {{files}}
tools:
  - read_file
  - grep
inputs:
  - name: files
    type: list[string]
    required: true
""")

    skill = SkillLoader.load_from_file(skill_file)

    assert skill.name == "code-review"
    assert skill.version == "1.0.0"
    assert len(skill.definition.tools) == 2
    assert len(skill.definition.inputs) == 1


def test_skill_loader_invalid_yaml(tmp_path):
    """Test loading invalid YAML."""
    skill_file = tmp_path / "invalid.yaml"
    skill_file.write_text("invalid: [unclosed")

    with pytest.raises(ValueError, match="Invalid YAML"):
        SkillLoader.load_from_file(skill_file)


def test_skill_loader_missing_fields(tmp_path):
    """Test loading YAML with missing required fields."""
    skill_file = tmp_path / "incomplete.yaml"
    skill_file.write_text("""
name: test
# missing description and other required fields
""")

    with pytest.raises(ValueError, match="Invalid skill definition"):
        SkillLoader.load_from_file(skill_file)


def test_skill_loader_from_directory(tmp_path):
    """Test loading multiple skills from directory."""
    # Create multiple skill files
    (tmp_path / "skill1.yaml").write_text("""
name: skill1
description: First skill
version: 1.0
instructions: Test
""")

    (tmp_path / "skill2.yml").write_text("""
name: skill2
description: Second skill
version: 2.0
instructions: Test
""")

    # Create invalid file (should be skipped)
    (tmp_path / "invalid.yaml").write_text("invalid")

    # Create non-yaml file (should be ignored)
    (tmp_path / "readme.txt").write_text("Not a skill")

    skills = SkillLoader.load_from_directory(tmp_path)

    assert len(skills) == 2
    skill_names = {s.name for s in skills}
    assert skill_names == {"skill1", "skill2"}


def test_skill_loader_nonexistent_directory(tmp_path):
    """Test loading from non-existent directory."""
    skills = SkillLoader.load_from_directory(tmp_path / "nonexistent")
    assert skills == []


def test_skill_registry_register():
    """Test registering skills."""
    registry = SkillRegistry()

    skill = Skill(
        definition=SkillDefinition(
            name="test",
            description="Test",
            version="1.0",
            instructions="Test",
        )
    )

    registry.register(skill)

    assert registry.get("test") == skill
    assert len(registry.list_skills()) == 1


def test_skill_registry_duplicate():
    """Test registering duplicate skill."""
    registry = SkillRegistry()

    skill = Skill(
        definition=SkillDefinition(
            name="test",
            description="Test",
            version="1.0",
            instructions="Test",
        )
    )

    registry.register(skill)

    with pytest.raises(ValueError, match="already registered"):
        registry.register(skill)


def test_skill_registry_get_nonexistent():
    """Test getting non-existent skill."""
    registry = SkillRegistry()

    assert registry.get("nonexistent") is None


def test_skill_registry_load_from_paths(tmp_path):
    """Test loading skills from multiple paths."""
    # Create two directories with skills
    dir1 = tmp_path / "skills1"
    dir1.mkdir()
    (dir1 / "skill1.yaml").write_text("""
name: skill1
description: Skill 1
version: 1.0
instructions: Test
""")

    dir2 = tmp_path / "skills2"
    dir2.mkdir()
    (dir2 / "skill2.yaml").write_text("""
name: skill2
description: Skill 2
version: 1.0
instructions: Test
""")

    registry = SkillRegistry()
    count = registry.load_from_paths([dir1, dir2])

    assert count == 2
    assert registry.get("skill1") is not None
    assert registry.get("skill2") is not None


def test_skill_registry_load_with_duplicates(tmp_path):
    """Test loading with duplicate skill names."""
    dir1 = tmp_path / "skills1"
    dir1.mkdir()
    (dir1 / "skill.yaml").write_text("""
name: duplicate
description: First
version: 1.0
instructions: Test
""")

    dir2 = tmp_path / "skills2"
    dir2.mkdir()
    (dir2 / "skill.yaml").write_text("""
name: duplicate
description: Second
version: 2.0
instructions: Test
""")

    registry = SkillRegistry()
    count = registry.load_from_paths([dir1, dir2])

    # Only first one should be registered
    assert count == 1
    skill = registry.get("duplicate")
    assert skill.definition.description == "First"
