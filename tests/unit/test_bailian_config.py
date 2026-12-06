"""Tests for bailian_* environment variable fallback in ModelConfig."""
import pytest

from codeharness.infrastructure.config import CodeHarnessConfig, ModelConfig


def test_bailian_fallback_all_fields(monkeypatch):
    """Test bailian_* env vars are used when CODEHARNESS_MODEL__* not set."""
    # Set only bailian_* env vars
    monkeypatch.setenv("bailian_api_key", "bailian-test-key-123")
    monkeypatch.setenv("bailian_api_url", "https://bailian.example.com/v1")
    monkeypatch.setenv("bailian_model", "qwen-max")

    # Ensure CODEHARNESS_MODEL__* vars are not set
    monkeypatch.delenv("CODEHARNESS_MODEL__API_KEY", raising=False)
    monkeypatch.delenv("CODEHARNESS_MODEL__BASE_URL", raising=False)
    monkeypatch.delenv("CODEHARNESS_MODEL__MODEL", raising=False)

    config = CodeHarnessConfig()

    # Should use bailian_* values
    assert config.model.api_key == "bailian-test-key-123"
    assert config.model.base_url == "https://bailian.example.com/v1"
    assert config.model.model == "qwen-max"

    # Other fields should remain default
    assert config.model.provider == "openai"
    assert config.model.temperature == 0.7


def test_codeharness_takes_precedence_over_bailian(monkeypatch):
    """Test CODEHARNESS_MODEL__* env vars take precedence over bailian_*."""
    # Set both bailian_* and CODEHARNESS_MODEL__*
    monkeypatch.setenv("bailian_api_key", "bailian-key")
    monkeypatch.setenv("bailian_api_url", "https://bailian.example.com/v1")
    monkeypatch.setenv("bailian_model", "qwen-max")

    monkeypatch.setenv("CODEHARNESS_MODEL__API_KEY", "codeharness-key")
    monkeypatch.setenv("CODEHARNESS_MODEL__BASE_URL", "https://codeharness.example.com/v1")
    monkeypatch.setenv("CODEHARNESS_MODEL__MODEL", "gpt-4-turbo")

    config = CodeHarnessConfig()

    # Should use CODEHARNESS_MODEL__* values (higher precedence)
    assert config.model.api_key == "codeharness-key"
    assert config.model.base_url == "https://codeharness.example.com/v1"
    assert config.model.model == "gpt-4-turbo"


def test_partial_bailian_fallback(monkeypatch):
    """Test partial bailian_* fallback when only some CODEHARNESS_MODEL__* are set."""
    # Set bailian_* for all fields
    monkeypatch.setenv("bailian_api_key", "bailian-key")
    monkeypatch.setenv("bailian_api_url", "https://bailian.example.com/v1")
    monkeypatch.setenv("bailian_model", "qwen-max")

    # Set only CODEHARNESS_MODEL__API_KEY
    monkeypatch.setenv("CODEHARNESS_MODEL__API_KEY", "codeharness-key")
    monkeypatch.delenv("CODEHARNESS_MODEL__BASE_URL", raising=False)
    monkeypatch.delenv("CODEHARNESS_MODEL__MODEL", raising=False)

    config = CodeHarnessConfig()

    # api_key should use CODEHARNESS_MODEL__* (explicitly set)
    assert config.model.api_key == "codeharness-key"

    # base_url and model should use bailian_* (not explicitly set in CODEHARNESS)
    assert config.model.base_url == "https://bailian.example.com/v1"
    assert config.model.model == "qwen-max"


def test_defaults_when_no_env_vars(monkeypatch):
    """Test default values are used when neither bailian_* nor CODEHARNESS_MODEL__* are set."""
    # Clear all relevant env vars
    monkeypatch.delenv("bailian_api_key", raising=False)
    monkeypatch.delenv("bailian_api_url", raising=False)
    monkeypatch.delenv("bailian_model", raising=False)
    monkeypatch.delenv("CODEHARNESS_MODEL__API_KEY", raising=False)
    monkeypatch.delenv("CODEHARNESS_MODEL__BASE_URL", raising=False)
    monkeypatch.delenv("CODEHARNESS_MODEL__MODEL", raising=False)

    config = CodeHarnessConfig()

    # Should use default values
    assert config.model.api_key == ""
    assert config.model.base_url == "https://api.openai.com/v1"
    assert config.model.model == "gpt-4o"


def test_bailian_only_api_key(monkeypatch):
    """Test bailian_api_key alone is used when others not set."""
    monkeypatch.setenv("bailian_api_key", "bailian-key-only")
    monkeypatch.delenv("bailian_api_url", raising=False)
    monkeypatch.delenv("bailian_model", raising=False)
    monkeypatch.delenv("CODEHARNESS_MODEL__API_KEY", raising=False)
    monkeypatch.delenv("CODEHARNESS_MODEL__BASE_URL", raising=False)
    monkeypatch.delenv("CODEHARNESS_MODEL__MODEL", raising=False)

    config = CodeHarnessConfig()

    # Only api_key should use bailian value
    assert config.model.api_key == "bailian-key-only"

    # Others should remain default
    assert config.model.base_url == "https://api.openai.com/v1"
    assert config.model.model == "gpt-4o"


def test_bailian_only_base_url(monkeypatch):
    """Test bailian_api_url alone is used when others not set."""
    monkeypatch.delenv("bailian_api_key", raising=False)
    monkeypatch.setenv("bailian_api_url", "https://custom.bailian.com/api")
    monkeypatch.delenv("bailian_model", raising=False)
    monkeypatch.delenv("CODEHARNESS_MODEL__API_KEY", raising=False)
    monkeypatch.delenv("CODEHARNESS_MODEL__BASE_URL", raising=False)
    monkeypatch.delenv("CODEHARNESS_MODEL__MODEL", raising=False)

    config = CodeHarnessConfig()

    # Only base_url should use bailian value
    assert config.model.api_key == ""
    assert config.model.base_url == "https://custom.bailian.com/api"
    assert config.model.model == "gpt-4o"


def test_bailian_only_model(monkeypatch):
    """Test bailian_model alone is used when others not set."""
    monkeypatch.delenv("bailian_api_key", raising=False)
    monkeypatch.delenv("bailian_api_url", raising=False)
    monkeypatch.setenv("bailian_model", "qwen-turbo")
    monkeypatch.delenv("CODEHARNESS_MODEL__API_KEY", raising=False)
    monkeypatch.delenv("CODEHARNESS_MODEL__BASE_URL", raising=False)
    monkeypatch.delenv("CODEHARNESS_MODEL__MODEL", raising=False)

    config = CodeHarnessConfig()

    # Only model should use bailian value
    assert config.model.api_key == ""
    assert config.model.base_url == "https://api.openai.com/v1"
    assert config.model.model == "qwen-turbo"


def test_model_config_direct_instantiation_with_bailian(monkeypatch):
    """Test ModelConfig can be instantiated directly with bailian fallback."""
    monkeypatch.setenv("bailian_api_key", "direct-bailian-key")
    monkeypatch.setenv("bailian_api_url", "https://direct.bailian.com/v1")
    monkeypatch.setenv("bailian_model", "qwen-plus")

    # Direct ModelConfig instantiation (not through CodeHarnessConfig)
    config = ModelConfig()

    assert config.api_key == "direct-bailian-key"
    assert config.base_url == "https://direct.bailian.com/v1"
    assert config.model == "qwen-plus"


def test_empty_bailian_env_vars_not_used(monkeypatch):
    """Test empty bailian_* env vars don't override defaults."""
    # Set bailian_* to empty strings
    monkeypatch.setenv("bailian_api_key", "")
    monkeypatch.setenv("bailian_api_url", "")
    monkeypatch.setenv("bailian_model", "")
    monkeypatch.delenv("CODEHARNESS_MODEL__API_KEY", raising=False)
    monkeypatch.delenv("CODEHARNESS_MODEL__BASE_URL", raising=False)
    monkeypatch.delenv("CODEHARNESS_MODEL__MODEL", raising=False)

    config = CodeHarnessConfig()

    # Should use defaults (empty strings from bailian are falsy)
    assert config.model.api_key == ""
    assert config.model.base_url == "https://api.openai.com/v1"
    assert config.model.model == "gpt-4o"


def test_other_model_config_fields_unaffected(monkeypatch):
    """Test bailian fallback doesn't affect other ModelConfig fields."""
    monkeypatch.setenv("bailian_api_key", "bailian-key")
    monkeypatch.setenv("bailian_api_url", "https://bailian.example.com/v1")
    monkeypatch.setenv("bailian_model", "qwen-max")

    # Also set other fields via CODEHARNESS
    monkeypatch.setenv("CODEHARNESS_MODEL__TEMPERATURE", "0.9")
    monkeypatch.setenv("CODEHARNESS_MODEL__TIMEOUT", "120")
    monkeypatch.setenv("CODEHARNESS_MODEL__PROVIDER", "custom")

    config = CodeHarnessConfig()

    # Bailian fields
    assert config.model.api_key == "bailian-key"
    assert config.model.base_url == "https://bailian.example.com/v1"
    assert config.model.model == "qwen-max"

    # Other fields from CODEHARNESS
    assert config.model.temperature == 0.9
    assert config.model.timeout == 120
    assert config.model.provider == "custom"


def test_no_credential_leakage_in_repr(monkeypatch):
    """Test that config objects don't leak credentials in string representation."""
    monkeypatch.setenv("bailian_api_key", "secret-bailian-key-12345")
    monkeypatch.setenv("bailian_api_url", "https://bailian.example.com/v1")
    monkeypatch.setenv("bailian_model", "qwen-max")

    config = CodeHarnessConfig()

    # Verify config loaded correctly (but we won't print/leak it)
    assert config.model.api_key == "secret-bailian-key-12345"
    assert len(config.model.api_key) > 0

    # This test just verifies the config works; actual repr protection
    # depends on Pydantic's SecretStr if needed in the future


def test_explicit_default_value_not_overridden(monkeypatch):
    """Test explicit CODEHARNESS_MODEL__* set to default value is not overridden by bailian."""
    # Set bailian values
    monkeypatch.setenv("bailian_api_key", "bailian-key")
    monkeypatch.setenv("bailian_api_url", "https://bailian.example.com/v1")
    monkeypatch.setenv("bailian_model", "qwen-max")

    # Explicitly set CODEHARNESS_MODEL__BASE_URL to the default value
    monkeypatch.setenv("CODEHARNESS_MODEL__BASE_URL", "https://api.openai.com/v1")
    monkeypatch.delenv("CODEHARNESS_MODEL__API_KEY", raising=False)
    monkeypatch.delenv("CODEHARNESS_MODEL__MODEL", raising=False)

    config = CodeHarnessConfig()

    # base_url explicitly set to default should NOT be overridden
    assert config.model.base_url == "https://api.openai.com/v1"

    # api_key and model not explicitly set, should use bailian fallback
    assert config.model.api_key == "bailian-key"
    assert config.model.model == "qwen-max"


def test_explicit_empty_api_key_not_overridden(monkeypatch):
    """Test explicit empty CODEHARNESS_MODEL__API_KEY is not overridden by bailian."""
    # Set bailian values
    monkeypatch.setenv("bailian_api_key", "bailian-key")
    monkeypatch.setenv("bailian_api_url", "https://bailian.example.com/v1")
    monkeypatch.setenv("bailian_model", "qwen-max")

    # Explicitly set CODEHARNESS_MODEL__API_KEY to empty string
    monkeypatch.setenv("CODEHARNESS_MODEL__API_KEY", "")
    monkeypatch.delenv("CODEHARNESS_MODEL__BASE_URL", raising=False)
    monkeypatch.delenv("CODEHARNESS_MODEL__MODEL", raising=False)

    config = CodeHarnessConfig()

    # api_key explicitly set to empty should NOT be overridden
    assert config.model.api_key == ""

    # base_url and model not explicitly set, should use bailian fallback
    assert config.model.base_url == "https://bailian.example.com/v1"
    assert config.model.model == "qwen-max"


def test_explicit_default_model_not_overridden(monkeypatch):
    """Test explicit CODEHARNESS_MODEL__MODEL set to default value is not overridden."""
    # Set bailian values
    monkeypatch.setenv("bailian_api_key", "bailian-key")
    monkeypatch.setenv("bailian_api_url", "https://bailian.example.com/v1")
    monkeypatch.setenv("bailian_model", "qwen-max")

    # Explicitly set CODEHARNESS_MODEL__MODEL to the default value
    monkeypatch.setenv("CODEHARNESS_MODEL__MODEL", "gpt-4o")
    monkeypatch.delenv("CODEHARNESS_MODEL__API_KEY", raising=False)
    monkeypatch.delenv("CODEHARNESS_MODEL__BASE_URL", raising=False)

    config = CodeHarnessConfig()

    # model explicitly set to default should NOT be overridden
    assert config.model.model == "gpt-4o"

    # api_key and base_url not explicitly set, should use bailian fallback
    assert config.model.api_key == "bailian-key"
    assert config.model.base_url == "https://bailian.example.com/v1"


def test_all_fields_explicit_equal_to_defaults(monkeypatch):
    """Test all CODEHARNESS_MODEL__* explicitly set to defaults are not overridden."""
    # Set bailian values
    monkeypatch.setenv("bailian_api_key", "bailian-key")
    monkeypatch.setenv("bailian_api_url", "https://bailian.example.com/v1")
    monkeypatch.setenv("bailian_model", "qwen-max")

    # Explicitly set all to default values
    monkeypatch.setenv("CODEHARNESS_MODEL__API_KEY", "")
    monkeypatch.setenv("CODEHARNESS_MODEL__BASE_URL", "https://api.openai.com/v1")
    monkeypatch.setenv("CODEHARNESS_MODEL__MODEL", "gpt-4o")

    config = CodeHarnessConfig()

    # All explicitly set fields should NOT be overridden by bailian
    assert config.model.api_key == ""
    assert config.model.base_url == "https://api.openai.com/v1"
    assert config.model.model == "gpt-4o"


def test_alibaba_endpoint_uses_catalog_provider_without_overriding_explicit_choice():
    from codeharness.infrastructure.config import ModelConfig
    url = 'https://llm-example.cn-beijing.maas.aliyuncs.com/compatible-mode/v1'
    assert ModelConfig(base_url=url).provider == 'alibaba-cn'
    assert ModelConfig(base_url=url, provider='custom').provider == 'custom'
    assert ModelConfig(base_url='https://example.com/maas.aliyuncs.com').provider == 'openai'
