"""Secure SKILL.md parsing and resource bounds."""
import hashlib
import os
import re
import stat
from pathlib import Path
from typing import Any

import yaml

from codeharness.skills.models import ParsedSkill

MAX_SKILL_FILE_BYTES = 256 * 1024
MAX_RESOURCE_FILE_BYTES = 2 * 1024 * 1024
MAX_RESOURCE_TOTAL_BYTES = 20 * 1024 * 1024
MAX_RESOURCE_FILES = 500
MAX_RESOURCE_DEPTH = 6
MAX_TEXT_PREVIEW_BYTES = 512 * 1024

NAME_PATTERN = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
KNOWN_FIELDS = {
    "name",
    "description",
    "license",
    "compatibility",
    "metadata",
    "allowed-tools",
    "disable-model-invocation",
}


class SkillParseError(ValueError):
    """A Skill could not be safely parsed or validated."""


def _json_safe(value: Any) -> Any:
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    if isinstance(value, dict):
        return {str(key): _json_safe(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_json_safe(item) for item in value]
    return str(value)


def _read_regular_file(path: Path, *, limit: int) -> bytes:
    flags = os.O_RDONLY
    if hasattr(os, "O_NOFOLLOW"):
        flags |= os.O_NOFOLLOW
    try:
        descriptor = os.open(path, flags)
    except OSError as error:
        raise SkillParseError(f"无法读取 {path.name}: {error}") from error
    try:
        info = os.fstat(descriptor)
        if not stat.S_ISREG(info.st_mode):
            raise SkillParseError(f"不是普通文件: {path.name}")
        if info.st_size > limit:
            raise SkillParseError(f"文件过大: {path.name}")
        with os.fdopen(descriptor, "rb", closefd=False) as handle:
            content = handle.read(limit + 1)
        if len(content) > limit:
            raise SkillParseError(f"文件过大: {path.name}")
        return content
    finally:
        os.close(descriptor)


def _split_frontmatter(raw: str) -> tuple[dict[str, Any], str]:
    lines = raw.splitlines(keepends=True)
    if not lines or lines[0].strip() != "---":
        raise SkillParseError("SKILL.md 必须以 YAML Frontmatter 开头")
    closing = None
    for index, line in enumerate(lines[1:], start=1):
        if line.strip() in {"---", "..."}:
            closing = index
            break
    if closing is None:
        raise SkillParseError("SKILL.md 的 Frontmatter 缺少结束标记")
    frontmatter_text = "".join(lines[1:closing])
    try:
        loaded = yaml.safe_load(frontmatter_text)
    except yaml.YAMLError as error:
        raise SkillParseError(f"Frontmatter YAML 无效: {error}") from error
    if not isinstance(loaded, dict):
        raise SkillParseError("Frontmatter 必须是键值映射")
    content = "".join(lines[closing + 1 :]).lstrip("\r\n")
    return loaded, content


def _validate_frontmatter(frontmatter: dict[str, Any], directory_name: str) -> ParsedSkill:
    name = frontmatter.get("name")
    if not isinstance(name, str):
        raise SkillParseError("name 必须是非空字符串")
    if not 1 <= len(name) <= 64 or not NAME_PATTERN.fullmatch(name):
        raise SkillParseError(
            "name 只能包含 1–64 个小写字母、数字和单个连字符，且不能以连字符开头或结尾"
        )
    if name != directory_name:
        raise SkillParseError(f"name 必须与目录名一致: 期望 {directory_name}，实际 {name}")

    description = frontmatter.get("description")
    if not isinstance(description, str) or not description.strip():
        raise SkillParseError("description 必须是非空字符串")
    if len(description) > 1024:
        raise SkillParseError("description 不能超过 1024 个字符")

    metadata_value = frontmatter.get("metadata", {})
    if metadata_value is None:
        metadata_value = {}
    if not isinstance(metadata_value, dict):
        raise SkillParseError("metadata 必须是字符串键值映射")
    metadata: dict[str, str] = {}
    for key, value in metadata_value.items():
        if not isinstance(key, str) or not isinstance(value, str):
            raise SkillParseError("metadata 的键和值都必须是字符串")
        metadata[key] = value

    license_value = frontmatter.get("license")
    if license_value is not None and not isinstance(license_value, str):
        raise SkillParseError("license 必须是字符串")
    compatibility_value = frontmatter.get("compatibility")
    if compatibility_value is not None and not isinstance(compatibility_value, str):
        raise SkillParseError("compatibility 必须是字符串")

    allowed_tools_value = frontmatter.get("allowed-tools", [])
    if allowed_tools_value in (None, ""):
        allowed_tools: tuple[str, ...] = ()
    elif isinstance(allowed_tools_value, str):
        allowed_tools = (allowed_tools_value,)
    elif isinstance(allowed_tools_value, list) and all(
        isinstance(item, str) for item in allowed_tools_value
    ):
        allowed_tools = tuple(allowed_tools_value)
    else:
        raise SkillParseError("allowed-tools 必须是字符串或字符串数组")

    disabled = frontmatter.get("disable-model-invocation") is True
    version_value = frontmatter.get("version", metadata.get("version"))
    version = str(version_value) if version_value is not None else None

    return ParsedSkill(
        name=name,
        description=description.strip(),
        content="",
        frontmatter=_json_safe(frontmatter),
        metadata=metadata,
        license=license_value,
        compatibility=compatibility_value,
        version=version,
        allowed_tools=allowed_tools,
        disable_model_invocation=disabled,
        content_hash="",
        directory_hash="",
        resources=(),
    )


def inspect_skill_directory(directory: Path) -> tuple[tuple[str, ...], str]:
    """Return bounded resource paths and a content digest for the whole Skill."""
    root = directory.resolve(strict=True)
    if directory.is_symlink():
        raise SkillParseError("Skill 目录不能是符号链接")
    digest = hashlib.sha256()
    resources: list[str] = []
    total_bytes = 0
    file_count = 0

    def visit(current: Path, depth: int) -> None:
        nonlocal total_bytes, file_count
        if depth > MAX_RESOURCE_DEPTH:
            raise SkillParseError(f"Skill 目录层级超过 {MAX_RESOURCE_DEPTH} 层")
        try:
            entries = sorted(os.scandir(current), key=lambda entry: entry.name)
        except OSError as error:
            raise SkillParseError(f"无法读取 Skill 目录: {error}") from error
        for entry in entries:
            path = Path(entry.path)
            relative = path.relative_to(root).as_posix()
            if entry.is_symlink():
                raise SkillParseError(f"不支持符号链接: {relative}")
            if entry.is_dir(follow_symlinks=False):
                visit(path, depth + 1)
                continue
            if not entry.is_file(follow_symlinks=False):
                raise SkillParseError(f"不支持特殊文件: {relative}")
            if relative == "SKILL.md":
                file_bytes = _read_regular_file(path, limit=MAX_SKILL_FILE_BYTES)
            else:
                info = entry.stat(follow_symlinks=False)
                if info.st_size > MAX_RESOURCE_FILE_BYTES:
                    raise SkillParseError(f"资源文件过大: {relative}")
                resources.append(relative)
                file_bytes = _read_regular_file(path, limit=MAX_RESOURCE_FILE_BYTES)
            file_count += 1
            if file_count > MAX_RESOURCE_FILES:
                raise SkillParseError(f"Skill 文件数超过 {MAX_RESOURCE_FILES}")
            total_bytes += len(file_bytes)
            if total_bytes > MAX_RESOURCE_TOTAL_BYTES:
                raise SkillParseError("Skill 资源总大小超过限制")
            digest.update(relative.encode("utf-8"))
            digest.update(b"\0")
            digest.update(str(len(file_bytes)).encode("ascii"))
            digest.update(b"\0")
            digest.update(hashlib.sha256(file_bytes).digest())

    visit(root, 1)
    return tuple(resources), f"sha256:{digest.hexdigest()}"


def parse_skill_directory(directory: Path) -> ParsedSkill:
    """Parse one Skill directory without executing or installing anything."""
    if directory.is_symlink():
        raise SkillParseError("Skill 目录不能是符号链接")
    root = directory.resolve(strict=True)
    if not root.is_dir():
        raise SkillParseError("Skill 路径不是目录")
    skill_file = root / "SKILL.md"
    if not skill_file.exists():
        raise SkillParseError("缺少 SKILL.md")
    if skill_file.is_symlink():
        raise SkillParseError("SKILL.md 不能是符号链接")
    raw_bytes = _read_regular_file(skill_file, limit=MAX_SKILL_FILE_BYTES)
    try:
        raw = raw_bytes.decode("utf-8-sig")
    except UnicodeDecodeError as error:
        raise SkillParseError("SKILL.md 必须是 UTF-8 文本") from error
    frontmatter, content = _split_frontmatter(raw)
    parsed = _validate_frontmatter(frontmatter, root.name)
    resources, directory_hash = inspect_skill_directory(root)
    content_hash = f"sha256:{hashlib.sha256(raw_bytes).hexdigest()}"
    return ParsedSkill(
        name=parsed.name,
        description=parsed.description,
        content=content,
        frontmatter=parsed.frontmatter,
        metadata=parsed.metadata,
        license=parsed.license,
        compatibility=parsed.compatibility,
        version=parsed.version,
        allowed_tools=parsed.allowed_tools,
        disable_model_invocation=parsed.disable_model_invocation,
        content_hash=content_hash,
        directory_hash=directory_hash,
        resources=resources,
    )


def read_skill_resource(directory: Path, relative_path: str) -> tuple[str, str]:
    """Read one UTF-8 text resource confined to a Skill directory."""
    normalized = relative_path.replace("\\", "/").strip("/")
    if not normalized or normalized.startswith("../") or "/../" in normalized:
        raise SkillParseError("资源路径必须位于 Skill 目录内")
    root = directory.resolve(strict=True)
    candidate_path = root / normalized
    current = root
    for part in Path(normalized).parts:
        current = current / part
        if current.is_symlink():
            raise SkillParseError("不支持符号链接资源")
    candidate = candidate_path.resolve(strict=True)
    try:
        candidate.relative_to(root)
    except ValueError as error:
        raise SkillParseError("资源路径越界") from error
    raw = _read_regular_file(candidate, limit=MAX_TEXT_PREVIEW_BYTES)
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError as error:
        raise SkillParseError("资源不是 UTF-8 文本") from error
    if "\x00" in text:
        raise SkillParseError("资源不是文本文件")
    return text, f"sha256:{hashlib.sha256(raw).hexdigest()}"
