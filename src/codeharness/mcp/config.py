"""MCP server configuration parsing, validation, and secret handling."""
from __future__ import annotations

import json
import os
import re
from collections.abc import Callable, Mapping
from enum import StrEnum
from pathlib import Path
from typing import Any
from urllib.parse import parse_qsl, urlencode, urlparse, urlsplit, urlunsplit

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class McpConfigError(ValueError):
    """A user-facing MCP configuration error."""


class McpTransportType(StrEnum):
    """Supported MCP transports."""

    STDIO = "stdio"
    HTTP = "http"
    SSE = "sse"


_ENV_REFERENCE = re.compile(r"^\$\{([A-Za-z_][A-Za-z0-9_]*)\}$")
_ENV_REFERENCE_ANYWHERE = re.compile(r"\$\{([A-Za-z_][A-Za-z0-9_]*)\}")
_LOOPBACK_HOSTS = {"127.0.0.1", "localhost", "::1"}
_SECRET_QUERY_PARAMS = {
    "access_token",
    "apikey",
    "api_key",
    "client_secret",
    "key",
    "password",
    "secret",
    "sig",
    "signature",
    "token",
}


def _secret_query_value(name: str) -> bool:
    return name.lower().replace("-", "_") in _SECRET_QUERY_PARAMS


def _rewrite_secret_query(url: str, replacer: Callable[[str, str], str]) -> str:
    parts = urlsplit(url)
    if not parts.query:
        return url
    params = parse_qsl(parts.query, keep_blank_values=True)
    rewritten = [
        (name, replacer(name, value) if _secret_query_value(name) else value)
        for name, value in params
    ]
    query = urlencode(rewritten, safe="{}*$")
    return urlunsplit((parts.scheme, parts.netloc, parts.path, query, parts.fragment))


def sanitize_url(url: str | None) -> str | None:
    """Mask literal sensitive query values while preserving env references."""
    if not url:
        return url

    def mask(_name: str, value: str) -> str:
        return value if _ENV_REFERENCE.match(value) else "***"

    return _rewrite_secret_query(url, mask)


def merge_url_secrets(existing_url: str | None, incoming_url: str | None) -> str | None:
    """Restore masked query values from the stored URL during an update."""
    if not existing_url or not incoming_url or "***" not in incoming_url:
        return incoming_url
    existing = dict(parse_qsl(urlsplit(existing_url).query, keep_blank_values=True))

    def restore(name: str, value: str) -> str:
        return existing.get(name, value) if value == "***" else value

    return _rewrite_secret_query(incoming_url, restore)


def _validate_name(value: str) -> str:
    normalized = value.strip()
    if normalized != value or not normalized:
        raise ValueError("服务器名称不能包含首尾空格且不能为空")
    if len(normalized) > 100:
        raise ValueError("服务器名称不能超过 100 个字符")
    if any(character in normalized for character in "\r\n\t"):
        raise ValueError("服务器名称不能包含控制字符")
    return normalized


def _validate_string_map(value: Mapping[str, str], *, label: str) -> dict[str, str]:
    result: dict[str, str] = {}
    for key, item in value.items():
        if not isinstance(key, str) or not key or len(key) > 200:
            raise ValueError(f"{label}名称无效")
        if any(character in key for character in "\r\n"):
            raise ValueError(f"{label}名称不能包含换行")
        if not isinstance(item, str):
            raise ValueError(f"{label}值必须是字符串")
        if len(item) > 10000 or any(character in item for character in "\r\n"):
            raise ValueError(f"{label}值无效")
        result[key] = item
    return result


class McpServerConfig(BaseModel):
    """Validated MCP server configuration.

    Secret values may be literal strings, but ``${ENV_NAME}`` references are
    resolved only when a connection is opened. API responses and exports never
    expose stored values.
    """

    model_config = ConfigDict(populate_by_name=True, extra="forbid")

    name: str = Field(min_length=1, max_length=100)
    transport_type: McpTransportType = Field(alias="type")
    command: str | None = None
    args: list[str] = Field(default_factory=list)
    env: dict[str, str] = Field(default_factory=dict)
    cwd: str | None = None
    url: str | None = None
    headers: dict[str, str] = Field(default_factory=dict)
    enabled: bool = False
    disabled_tools: list[str] = Field(default_factory=list, alias="disabledTools")
    trusted: bool = False
    timeout: float = Field(default=30.0, gt=0, le=300)
    call_timeout: float = Field(default=60.0, gt=0, le=600, alias="callTimeout")

    @field_validator("name")
    @classmethod
    def valid_name(cls, value: str) -> str:
        return _validate_name(value)

    @field_validator("args")
    @classmethod
    def valid_args(cls, value: list[str]) -> list[str]:
        if any(not isinstance(item, str) or "\x00" in item for item in value):
            raise ValueError("参数必须是有效字符串")
        if len(value) > 200:
            raise ValueError("参数数量不能超过 200 个")
        return value

    @field_validator("env")
    @classmethod
    def valid_env(cls, value: dict[str, str]) -> dict[str, str]:
        return _validate_string_map(value, label="环境变量")

    @field_validator("headers")
    @classmethod
    def valid_headers(cls, value: dict[str, str]) -> dict[str, str]:
        return _validate_string_map(value, label="请求头")

    @field_validator("disabled_tools")
    @classmethod
    def valid_disabled_tools(cls, value: list[str]) -> list[str]:
        if any(not isinstance(item, str) or not item.strip() for item in value):
            raise ValueError("禁用工具名称不能为空")
        if len(value) != len(set(value)):
            raise ValueError("禁用工具名称不能重复")
        if len(value) > 1000:
            raise ValueError("禁用工具数量不能超过 1000 个")
        return value

    @model_validator(mode="after")
    def validate_transport_fields(self) -> McpServerConfig:
        if self.transport_type is McpTransportType.STDIO:
            if not self.command or not self.command.strip():
                raise ValueError("STDIO 服务器必须提供启动命令")
            if self.url:
                raise ValueError("STDIO 服务器不能同时配置 URL")
            if self.headers:
                raise ValueError("STDIO 服务器不能配置 HTTP 请求头")
        else:
            if not self.url or not self.url.strip():
                raise ValueError("HTTP 服务器必须提供 URL")
            if self.command:
                raise ValueError("HTTP 服务器不能同时配置启动命令")
            if self.args:
                raise ValueError("HTTP 服务器不能配置启动参数")
            parsed = urlparse(self.url)
            if parsed.scheme not in {"http", "https"} or not parsed.hostname:
                raise ValueError("MCP URL 必须是有效的 HTTP(S) 地址")
            if parsed.username or parsed.password:
                raise ValueError("MCP URL 不能包含用户名或密码")
            if self.headers and parsed.scheme == "http" and parsed.hostname.lower() not in _LOOPBACK_HOSTS:
                raise ValueError("远程 MCP 请求头只能通过 HTTPS 发送")
        if self.cwd:
            cwd = Path(self.cwd).expanduser()
            if not cwd.is_absolute():
                raise ValueError("MCP 工作目录必须是绝对路径")
        return self

    def resolved_env(self) -> dict[str, str]:
        """Resolve environment references for a STDIO process."""
        return {key: _resolve_reference(value, f"环境变量 {key}") for key, value in self.env.items()}

    def resolved_headers(self) -> dict[str, str]:
        """Resolve header references for an HTTP connection."""
        return {key: _resolve_reference(value, f"请求头 {key}") for key, value in self.headers.items()}

    def resolved_url(self) -> str:
        """Resolve an environment reference embedded in the server URL."""
        if not self.url:
            return ""
        return _ENV_REFERENCE_ANYWHERE.sub(
            lambda match: _resolve_reference(
                match.group(0),
                f"MCP URL 引用的环境变量 {match.group(1)}",
            ),
            self.url,
        )

    def resolved_cwd(self) -> str | None:
        """Return an absolute working directory or None."""
        return str(Path(self.cwd).expanduser().resolve()) if self.cwd else None

    def storage_dict(self) -> dict[str, Any]:
        """Serialize non-secret structural fields for the existing settings table."""
        return {
            "type": self.transport_type.value,
            "command": self.command,
            "args": self.args,
            "env": self.env,
            "cwd": self.cwd,
            "url": self.url,
            "headers": self.headers,
            "disabledTools": self.disabled_tools,
            "timeout": self.timeout,
            "callTimeout": self.call_timeout,
        }

    def sanitized_dict(self) -> dict[str, Any]:
        """Serialize for UI/export without exposing secret values."""
        return {
            "type": self.transport_type.value,
            "command": self.command,
            "args": self.args,
            "cwd": self.cwd,
            "url": sanitize_url(self.url),
            "env": {
                key: value if _ENV_REFERENCE.match(value) else "***"
                for key, value in self.env.items()
            },
            "headers": {
                key: value if _ENV_REFERENCE.match(value) else "***"
                for key, value in self.headers.items()
            },
            "enabled": self.enabled,
            "disabledTools": self.disabled_tools,
        }

    def connection_fingerprint(self) -> tuple[Any, ...]:
        """Fields that require a new trust confirmation when changed."""
        return (
            self.transport_type.value,
            self.command,
            tuple(self.args),
            tuple(sorted(self.env.items())),
            self.cwd,
            self.url,
            tuple(sorted(self.headers.items())),
        )

    def redact(self, value: object) -> str:
        """Redact resolved secrets from an error message."""
        text = str(value)
        secrets: set[str] = set()
        for raw in [*self.env.values(), *self.headers.values()]:
            match = _ENV_REFERENCE.match(raw)
            if match:
                secret = os.environ.get(match.group(1))
                if secret:
                    secrets.add(secret)
            elif raw:
                secrets.add(raw)
        if self.url:
            for name, value in parse_qsl(urlsplit(self.url).query, keep_blank_values=True):
                if _secret_query_value(name) and value and not _ENV_REFERENCE.match(value):
                    secrets.add(value)
            for match in _ENV_REFERENCE_ANYWHERE.finditer(self.url):
                secret = os.environ.get(match.group(1))
                if secret:
                    secrets.add(secret)
        for secret in sorted(secrets, key=len, reverse=True):
            text = text.replace(secret, "***")
        return text

    @classmethod
    def from_stored(
        cls,
        *,
        name: str,
        config: Mapping[str, Any],
        trusted: bool,
        enabled: bool,
    ) -> McpServerConfig:
        raw = dict(config)
        transport = raw.pop("type", None) or raw.pop("transport", None)
        if transport is None:
            raise McpConfigError("MCP 配置缺少 type 字段")
        raw["type"] = transport
        raw.setdefault("disabledTools", raw.pop("disabled_tools", []))
        raw.setdefault("callTimeout", raw.pop("call_timeout", 60.0))
        return cls(
            name=name,
            trusted=trusted,
            enabled=enabled,
            **raw,
        )


def _resolve_reference(value: str, label: str) -> str:
    match = _ENV_REFERENCE.match(value)
    if match is None:
        return value
    resolved = os.environ.get(match.group(1))
    if resolved is None:
        raise McpConfigError(f"{label} 引用的环境变量 {match.group(1)} 未设置")
    return resolved


def parse_mcp_servers(payload: Mapping[str, Any]) -> list[McpServerConfig]:
    """Parse a standard ``mcpServers`` object into validated configurations."""
    if not isinstance(payload, Mapping):
        raise McpConfigError("MCP 导入内容必须是 JSON 对象")
    servers = payload.get("mcpServers")
    if not isinstance(servers, Mapping):
        raise McpConfigError("MCP 导入内容缺少 mcpServers 对象")
    if not servers:
        raise McpConfigError("mcpServers 不能为空")
    if len(servers) > 100:
        raise McpConfigError("一次最多导入 100 个 MCP Server")

    result: list[McpServerConfig] = []
    for name, raw in servers.items():
        if not isinstance(name, str):
            raise McpConfigError("MCP Server 名称必须是字符串")
        if not isinstance(raw, Mapping):
            raise McpConfigError(f"MCP Server {name} 的配置必须是对象")
        item = dict(raw)
        transport = item.get("type")
        if transport is None:
            has_command = "command" in item
            has_url = "url" in item
            if has_command == has_url:
                raise McpConfigError(
                    f"MCP Server {name} 缺少 type，且无法仅根据 command 或 url 推断"
                )
            transport = "stdio" if has_command else "http"
        item["type"] = transport
        item.setdefault("enabled", False)
        item.setdefault("disabledTools", item.pop("disabled_tools", []))
        item.setdefault("callTimeout", item.pop("call_timeout", 60.0))
        item.pop("trusted", None)
        try:
            result.append(McpServerConfig(name=name, trusted=False, **item))
        except ValueError as error:
            raise McpConfigError(f"MCP Server {name} 配置无效：{error}") from error
    return result


def export_mcp_servers(configs: list[McpServerConfig]) -> dict[str, Any]:
    """Export configurations with secret values replaced by references."""
    return {
        "mcpServers": {
            config.name: config.sanitized_dict()
            for config in configs
        }
    }


def json_object(value: str, *, label: str) -> dict[str, Any]:
    """Parse a JSON object from a form field."""
    try:
        parsed = json.loads(value)
    except json.JSONDecodeError as error:
        raise McpConfigError(f"{label}不是有效 JSON：{error.msg}") from error
    if not isinstance(parsed, dict):
        raise McpConfigError(f"{label}必须是 JSON 对象")
    return parsed
