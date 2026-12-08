from unittest.mock import patch

import pytest
from click.testing import CliRunner
from fastapi.testclient import TestClient

from codeharness.api.cli import main
from codeharness.api.server import ServiceConfig, app


def test_service_config_accepts_comma_separated_cors_origins(monkeypatch):
    monkeypatch.setenv(
        "CODEHARNESS_API_CORS_ORIGINS",
        "http://127.0.0.1:5173, https://example.test",
    )

    config = ServiceConfig()

    assert config.cors_origins == ["http://127.0.0.1:5173", "https://example.test"]


def test_service_config_accepts_json_cors_origins(monkeypatch):
    monkeypatch.setenv(
        "CODEHARNESS_API_CORS_ORIGINS",
        '["http://127.0.0.1:5173", "https://example.test"]',
    )

    config = ServiceConfig()

    assert config.cors_origins == ["http://127.0.0.1:5173", "https://example.test"]


def test_service_config_rejects_wildcard_cors_origin(monkeypatch):
    monkeypatch.setenv("CODEHARNESS_API_CORS_ORIGINS", "*")

    with pytest.raises(ValueError, match="wildcard"):
        ServiceConfig()


def test_service_config_rejects_cors_origin_with_path(monkeypatch):
    monkeypatch.setenv("CODEHARNESS_API_CORS_ORIGINS", "https://example.test/app")

    with pytest.raises(ValueError, match="scheme, host"):
        ServiceConfig()


def test_service_config_rejects_cors_origin_with_credentials(monkeypatch):
    monkeypatch.setenv("CODEHARNESS_API_CORS_ORIGINS", "https://user:pass@example.test")

    with pytest.raises(ValueError, match="credentials"):
        ServiceConfig()


def test_cors_allows_configured_local_frontend_origin():
    client = TestClient(app)

    response = client.options(
        "/api/workspaces",
        headers={
            "Origin": "http://127.0.0.1:5173",
            "Access-Control-Request-Method": "GET",
        },
    )

    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == "http://127.0.0.1:5173"


def test_cors_rejects_unconfigured_origin():
    client = TestClient(app)

    response = client.options(
        "/api/workspaces",
        headers={
            "Origin": "https://untrusted.example",
            "Access-Control-Request-Method": "GET",
        },
    )

    assert "access-control-allow-origin" not in response.headers


def test_api_command_passes_explicit_options():
    runner = CliRunner()

    with patch("codeharness.api.cli.start_server") as start:
        result = runner.invoke(
            main,
            [
                "--host",
                "127.0.0.1",
                "--port",
                "8899",
                "--data-dir",
                "/tmp/codeharness-data",
                "--database-path",
                "/tmp/codeharness.db",
            ],
        )

    assert result.exit_code == 0, result.output
    config = start.call_args.args[0]
    assert config.host == "127.0.0.1"
    assert config.port == 8899
    assert config.data_dir == "/tmp/codeharness-data"
    assert config.database_path == "/tmp/codeharness.db"
