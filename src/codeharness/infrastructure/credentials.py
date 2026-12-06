"""Local, permission-restricted storage for provider credentials."""
import json
import os
from pathlib import Path
from typing import Any


class LocalCredentialStore:
    """Store secrets outside the application database.

    The file is restricted to the current operating-system user. Credentials are
    intentionally excluded from API responses, logs and Models.dev requests.
    """

    def __init__(self, data_dir: Path) -> None:
        self.data_dir = data_dir
        self.path = data_dir / "provider-credentials.json"

    def _load(self) -> dict[str, dict[str, Any]]:
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            return data if isinstance(data, dict) else {}
        except (OSError, json.JSONDecodeError, TypeError):
            return {}

    def _save(self, data: dict[str, dict[str, Any]]) -> None:
        self.data_dir.mkdir(parents=True, exist_ok=True)
        try:
            os.chmod(self.data_dir, 0o700)
        except OSError:
            pass
        temporary = self.path.with_suffix(".tmp")
        descriptor = os.open(temporary, os.O_CREAT | os.O_WRONLY | os.O_TRUNC, 0o600)
        try:
            with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
                json.dump(data, handle, ensure_ascii=False, indent=2)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temporary, self.path)
            os.chmod(self.path, 0o600)
        finally:
            if temporary.exists():
                temporary.unlink(missing_ok=True)

    def get(self, provider_id: str) -> dict[str, Any]:
        value = self._load().get(provider_id, {})
        if not isinstance(value, dict):
            return {}
        api_key = value.get("api_key")
        headers = value.get("headers")
        return {
            "api_key": api_key if isinstance(api_key, str) else "",
            "headers": {
                str(key): str(header_value)
                for key, header_value in headers.items()
                if isinstance(header_value, str)
            }
            if isinstance(headers, dict)
            else {},
        }

    def has_secret(self, provider_id: str) -> bool:
        credentials = self.get(provider_id)
        return bool(credentials["api_key"] or credentials["headers"])

    def set(
        self,
        provider_id: str,
        *,
        api_key: str | None = None,
        headers: dict[str, str] | None = None,
        clear_api_key: bool = False,
    ) -> None:
        data = self._load()
        current = data.get(provider_id)
        credentials = current if isinstance(current, dict) else {}
        if clear_api_key:
            credentials.pop("api_key", None)
        elif api_key is not None:
            if api_key:
                credentials["api_key"] = api_key
            else:
                credentials.pop("api_key", None)
        if headers is not None:
            if headers:
                credentials["headers"] = headers
            else:
                credentials.pop("headers", None)
        if credentials:
            data[provider_id] = credentials
        else:
            data.pop(provider_id, None)
        self._save(data)

    def delete(self, provider_id: str) -> None:
        data = self._load()
        if provider_id in data:
            data.pop(provider_id)
            self._save(data)
