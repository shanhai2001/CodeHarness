"""Tests for standard Agent Skills discovery, trust and activation."""
from pathlib import Path

import pytest
from langchain_core.messages import HumanMessage

from codeharness.agent.nodes import (
    AVAILABLE_SKILLS_MARKER,
    SKILL_CONTEXT_MARKER,
    _with_skill_context,
)
from codeharness.skills import importer as importer_module
from codeharness.skills.importer import SkillImporter
from codeharness.skills.models import InvocationPolicy, SkillScope
from codeharness.skills.parser import SkillParseError, parse_skill_directory
from codeharness.skills.service import SkillError, SkillManager, SkillService
from codeharness.skills.tools import LoadSkillTool
from codeharness.workspace.filesystem import FileSystem


def write_skill(
    directory: Path,
    *,
    name: str | None = None,
    description: str = "Review code for correctness",
    extra: str = "",
    body: str = "# Instructions\n\nReview the change.",
) -> Path:
    skill_dir = directory / (name or "code-review")
    skill_dir.mkdir(parents=True)
    (skill_dir / "SKILL.md").write_text(
        "---\n"
        f"name: {name or 'code-review'}\n"
        f"description: {description}\n"
        "metadata:\n"
        "  author: example\n"
        '  version: "1.0.0"\n'
        f"{extra}"
        "---\n\n"
        f"{body}\n",
        encoding="utf-8",
    )
    return skill_dir


def test_parse_standard_skill_and_resources(tmp_path):
    skill = write_skill(tmp_path)
    references = skill / "references"
    references.mkdir()
    (references / "security.md").write_text("Check secrets.", encoding="utf-8")

    parsed = parse_skill_directory(skill)

    assert parsed.name == "code-review"
    assert parsed.description == "Review code for correctness"
    assert parsed.version == "1.0.0"
    assert parsed.resources == ("references/security.md",)
    assert parsed.content.startswith("# Instructions")
    assert parsed.directory_hash.startswith("sha256:")


@pytest.mark.parametrize(
    "directory_name, content, message",
    [
        ("no-frontmatter", "# no frontmatter", "Frontmatter"),
        ("code-review", "---\nname: wrong\ndescription: x\n---\nbody", "目录名一致"),
        ("bad_name", "---\nname: bad_name\ndescription: x\n---\nbody", "name"),
        ("empty", "---\nname: empty\ndescription: ''\n---\nbody", "description"),
        ("broken", "---\nname: broken\ndescription: [\n---\nbody", "YAML"),
    ],
)
def test_parser_rejects_invalid_metadata(tmp_path, directory_name, content, message):
    skill = tmp_path / directory_name
    skill.mkdir()
    (skill / "SKILL.md").write_text(content, encoding="utf-8")

    with pytest.raises(SkillParseError, match=message):
        parse_skill_directory(skill)


def test_parser_rejects_symlinks(tmp_path):
    skill = write_skill(tmp_path)
    (skill / "references").mkdir()
    (skill / "references" / "link.md").symlink_to(tmp_path / "outside.md")

    with pytest.raises(SkillParseError, match="符号链接"):
        parse_skill_directory(skill)


def test_registry_project_scope_overrides_global_and_isolates_workspace(tmp_path):
    data_dir = tmp_path / "data"
    workspace_a = tmp_path / "workspace-a"
    workspace_b = tmp_path / "workspace-b"
    workspace_a.mkdir()
    workspace_b.mkdir()
    write_skill(data_dir / "skills", description="Global review")
    write_skill(workspace_a / ".agents" / "skills", description="Project review")

    service_a = SkillService(
        data_dir=data_dir,
        workspace_id="a",
        workspace_path=workspace_a,
    )
    records_a = service_a.list_skills()
    project = next(record for record in records_a if record.scope is SkillScope.PROJECT)
    global_record = next(
        record
        for record in records_a
        if record.scope is SkillScope.GLOBAL and record.name == "code-review"
    )

    assert project.effective is True
    assert global_record.effective is False
    assert global_record.shadowed_by_id == project.id

    service_b = SkillService(
        data_dir=data_dir,
        workspace_id="b",
        workspace_path=workspace_b,
    )
    records_b = service_b.list_skills()
    assert {
        record.scope for record in records_b if record.name == "code-review"
    } == {SkillScope.GLOBAL}
    global_b = next(
        record
        for record in records_b
        if record.scope is SkillScope.GLOBAL and record.name == "code-review"
    )
    assert global_b.id == global_record.id


def test_invalid_higher_priority_entry_does_not_fall_back(tmp_path):
    data_dir = tmp_path / "data"
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    write_skill(data_dir / "skills", description="Global valid")
    invalid = workspace / ".agents" / "skills" / "code-review"
    invalid.mkdir(parents=True)
    (invalid / "SKILL.md").write_text(
        "---\nname: wrong\ndescription: Project invalid\n---\nbody",
        encoding="utf-8",
    )

    service = SkillService(
        data_dir=data_dir,
        workspace_id="workspace",
        workspace_path=workspace,
    )
    records = service.list_skills()
    project = next(record for record in records if record.scope is SkillScope.PROJECT)
    global_record = next(
        record
        for record in records
        if record.scope is SkillScope.GLOBAL and record.name == "code-review"
    )

    assert project.effective is False
    assert global_record.effective is False
    assert service.auto_skills() == []


def test_trust_policy_file_change_and_manual_only(tmp_path):
    data_dir = tmp_path / "data"
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    skill = write_skill(
        data_dir / "skills",
        extra="disable-model-invocation: true\n",
    )
    references = skill / "references"
    references.mkdir()
    (references / "security.md").write_text("Check secrets.", encoding="utf-8")
    service = SkillService(
        data_dir=data_dir,
        workspace_id=None,
        workspace_path=workspace,
    )
    record = next(item for item in service.list_skills() if item.name == "code-review")
    assert record.trusted is False
    assert service.auto_skills() == []
    with pytest.raises(SkillError, match="信任"):
        service.activate_manual([record.id])

    trusted = service.set_trust(record.id, True)
    assert trusted.trusted is True
    assert trusted.policy is InvocationPolicy.MANUAL
    assert service.auto_skills() == []
    assert len(service.activate_manual([record.id])) == 1

    service.set_policy(record.id, InvocationPolicy.DISABLED)
    assert service.get(record.id).policy is InvocationPolicy.DISABLED
    with pytest.raises(SkillError, match="禁用"):
        service.activate_manual([record.id])

    service.set_policy(record.id, InvocationPolicy.AUTO)
    activation = service.activate_manual([record.id])
    (skill / "SKILL.md").write_text(
        "---\nname: code-review\ndescription: Changed\n---\nnew body",
        encoding="utf-8",
    )
    changed = service.get(record.id)
    assert changed.trusted is False
    assert any("重新确认信任" in issue for issue in changed.issues)
    assert service.revalidate_activations(activation) == activation
    with pytest.raises(SkillError, match="信任"):
        service.read_resource("code-review", "references/security.md")

    service.set_trust(record.id, False)
    assert service.revalidate_activations(activation) == []


def test_load_skill_tool_returns_content_and_activation(tmp_path):
    data_dir = tmp_path / "data"
    write_skill(data_dir / "skills")
    service = SkillService(
        data_dir=data_dir,
        workspace_id=None,
        workspace_path=tmp_path,
    )
    record = next(item for item in service.list_skills() if item.name == "code-review")
    service.set_trust(record.id, True)

    result = LoadSkillTool(service).execute(
        {"name": "code-review"},
        {"activated_skill_ids": [], "activated_skill_ids_present": []},
    )

    assert result.status == "success"
    assert result.content["content"].startswith("# Instructions")
    assert result.content["skill_activation"]["invocation"] == "auto"
    assert result.content["context_marker"] == f"[CodeHarness Skill: {record.id}]"


def test_skill_resource_reader_only_exposes_trusted_skill(tmp_path):
    data_dir = tmp_path / "data"
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    skill = write_skill(data_dir / "skills")
    (skill / "references").mkdir()
    (skill / "references" / "security.md").write_text("secret checklist", encoding="utf-8")
    service = SkillService(
        data_dir=data_dir,
        workspace_id=None,
        workspace_path=workspace,
    )
    filesystem = FileSystem(
        workspace,
        skill_resource_reader=service.skill_read_resolver(),
    )
    record = next(item for item in service.list_skills() if item.name == "code-review")
    path = "skill://code-review/references/security.md"
    assert filesystem.read_file(path)["status"] == "error"

    service.set_trust(record.id, True)
    result = filesystem.read_file(path)
    assert result["status"] == "success"
    assert "secret checklist" in result["content"]


def test_context_injection_recovers_after_compaction_without_duplicates(tmp_path):
    data_dir = tmp_path / "data"
    write_skill(data_dir / "skills")
    service = SkillService(
        data_dir=data_dir,
        workspace_id=None,
        workspace_path=tmp_path,
    )
    record = next(item for item in service.list_skills() if item.name == "code-review")
    service.set_trust(record.id, True)
    activation = service.activate_manual([record.id])[0]
    base = [HumanMessage(content="user request")]

    injected = _with_skill_context(
        base,
        available_context=service.available_skills_context(),
        activations=[activation],
    )
    assert any(AVAILABLE_SKILLS_MARKER in str(message.content) for message in injected)
    assert any(SKILL_CONTEXT_MARKER in str(message.content) for message in injected)

    restored = _with_skill_context(
        injected,
        available_context=service.available_skills_context(),
        activations=[activation],
    )
    assert sum(
        str(message.content).startswith(SKILL_CONTEXT_MARKER)
        for message in restored
    ) == 1
    assert sum(
        str(message.content).startswith(AVAILABLE_SKILLS_MARKER)
        for message in restored
    ) == 1


def test_importer_imports_and_removes_only_managed_skill(tmp_path):
    data_dir = tmp_path / "data"
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    source = tmp_path / "source"
    write_skill(source)
    manager = SkillManager(data_dir)
    importer = SkillImporter(manager)
    candidates = importer.discover(
        source,
        workspace_id="workspace",
        workspace_path=workspace,
    )

    assert len(candidates) == 1
    assert candidates[0].error is None
    results = importer.import_selected(
        candidate_ids=[candidates[0].candidate_id],
        scope=SkillScope.PROJECT,
        workspace_id="workspace",
        workspace_path=workspace,
    )

    assert results[0].status == "imported"
    target = workspace / ".agents" / "skills" / "code-review"
    assert (target / "SKILL.md").is_file()
    service = manager.service("workspace", workspace)
    record = next(item for item in service.list_skills() if item.name == "code-review")
    assert record.managed is True

    write_skill(workspace / ".agents" / "skills", name="external")
    external_record = next(
        item for item in service.list_skills() if item.name == "external"
    )
    with pytest.raises(SkillParseError, match="外部发现"):
        importer.remove(
            external_record.id,
            workspace_id="workspace",
            workspace_path=workspace,
        )

    importer.remove(
        record.id,
        workspace_id="workspace",
        workspace_path=workspace,
    )
    assert not target.exists()


def test_importer_rejects_symlink_candidate(tmp_path):
    source = tmp_path / "source"
    skill = write_skill(source)
    (skill / "references").mkdir()
    (skill / "references" / "link.md").symlink_to(tmp_path / "outside.md")
    manager = SkillManager(tmp_path / "data")
    importer = SkillImporter(manager)

    candidates = importer.discover(
        source,
        workspace_id=None,
        workspace_path=None,
    )

    assert len(candidates) == 1
    assert "符号链接" in (candidates[0].error or "")


def test_import_replace_failure_restores_previous_managed_skill(
    tmp_path,
    monkeypatch,
):
    data_dir = tmp_path / "data"
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    source = tmp_path / "source"
    skill = write_skill(source, body="# Version one")
    manager = SkillManager(data_dir)
    importer = SkillImporter(manager)

    candidates = importer.discover(
        source,
        workspace_id="workspace",
        workspace_path=workspace,
    )
    imported = importer.import_selected(
        candidate_ids=[candidates[0].candidate_id],
        scope=SkillScope.PROJECT,
        workspace_id="workspace",
        workspace_path=workspace,
    )
    assert imported[0].status == "imported"
    target = workspace / ".agents" / "skills" / "code-review"
    assert "# Version one" in (target / "SKILL.md").read_text(encoding="utf-8")

    (skill / "SKILL.md").write_text(
        (skill / "SKILL.md").read_text(encoding="utf-8").replace(
            "# Version one",
            "# Version two",
        ),
        encoding="utf-8",
    )
    refreshed = importer.discover(
        source,
        workspace_id="workspace",
        workspace_path=workspace,
    )

    def fail_copy_check(_directory):
        raise SkillParseError("复制后的 Skill 校验失败")

    monkeypatch.setattr(
        importer_module,
        "inspect_skill_directory",
        fail_copy_check,
    )
    replaced = importer.import_selected(
        candidate_ids=[refreshed[0].candidate_id],
        scope=SkillScope.PROJECT,
        workspace_id="workspace",
        workspace_path=workspace,
        overwrite=True,
    )

    assert replaced[0].status == "error"
    assert "# Version one" in (target / "SKILL.md").read_text(encoding="utf-8")
    assert not list(target.parent.glob(".backup-*"))
