"""Tests for model registry."""
import tempfile
from pathlib import Path

import pytest

from codeharness.agent.model_registry import ModelInfo, ModelRegistry, ReasoningConfig, ReasoningOption


@pytest.fixture
def temp_cache_dir():
    """Create a temporary cache directory."""
    with tempfile.TemporaryDirectory() as tmpdir:
        yield Path(tmpdir)


@pytest.fixture
def registry(temp_cache_dir):
    """Create a model registry."""
    return ModelRegistry(temp_cache_dir, supported_controls={"effort"})


@pytest.fixture
def sample_capabilities():
    """Sample Models.dev capabilities data."""
    return {
        "openai": {
            "models": {
                "gpt-4o": {
                    "reasoning": True,
                    "reasoning_options": [
                        {"type": "effort", "values": ["low", "medium", "high"]}
                    ]
                },
                "o1-preview": {
                    "reasoning": True,
                    "reasoning_options": [
                        {"type": "effort", "values": ["low", "medium", "high"]}
                    ]
                },
                "gpt-3.5-turbo": {
                    "reasoning": False
                }
            }
        }
    }


def test_parse_reasoning_options_with_effort(registry, sample_capabilities):
    """Test parsing effort-based reasoning options."""
    registry._capabilities_cache = sample_capabilities
    
    config = registry._parse_reasoning_options("openai", "gpt-4o")
    
    assert config is not None
    assert len(config.options) == 3
    assert config.options[0].id == "low"
    assert config.options[1].id == "medium"
    assert config.options[2].id == "high"


def test_parse_reasoning_options_no_capability(registry, sample_capabilities):
    """Test parsing model without reasoning capability."""
    registry._capabilities_cache = sample_capabilities
    
    config = registry._parse_reasoning_options("openai", "gpt-3.5-turbo")
    
    assert config is None


def test_parse_reasoning_options_missing_model(registry, sample_capabilities):
    """Test parsing non-existent model."""
    registry._capabilities_cache = sample_capabilities
    
    config = registry._parse_reasoning_options("openai", "non-existent")
    
    assert config is None


def test_parse_reasoning_options_missing_provider(registry, sample_capabilities):
    """Test parsing non-existent provider."""
    registry._capabilities_cache = sample_capabilities
    
    config = registry._parse_reasoning_options("non-existent", "model")
    
    assert config is None


def test_parse_reasoning_options_budget_tokens_ignored(registry):
    """Test that budget_tokens type is ignored."""
    registry._capabilities_cache = {
        "openai": {
            "models": {
                "test-model": {
                    "reasoning": True,
                    "reasoning_options": [
                        {"type": "budget_tokens", "max": 10000}
                    ]
                }
            }
        }
    }
    
    config = registry._parse_reasoning_options("openai", "test-model")
    
    # Should return None because budget_tokens is ignored
    assert config is None


def test_parse_reasoning_options_unsupported_control(registry):
    """Test that unsupported control types are ignored."""
    registry._capabilities_cache = {
        "openai": {
            "models": {
                "test-model": {
                    "reasoning": True,
                    "reasoning_options": [
                        {"type": "toggle", "values": ["on", "off"]}
                    ]
                }
            }
        }
    }
    
    # Registry only supports "effort", not "toggle"
    config = registry._parse_reasoning_options("openai", "test-model")
    
    assert config is None


def test_parse_reasoning_options_toggle_supported():
    """Test toggle support when explicitly enabled."""
    registry = ModelRegistry(Path("/tmp"), supported_controls={"effort", "toggle"})
    registry._capabilities_cache = {
        "provider": {
            "models": {
                "test-model": {
                    "reasoning": True,
                    "reasoning_options": [
                        {"type": "toggle"}
                    ]
                }
            }
        }
    }
    
    config = registry._parse_reasoning_options("provider", "test-model")
    
    assert config is not None
    assert len(config.options) == 2
    assert config.options[0].id == "on"
    assert config.options[1].id == "off"


def test_get_model_info_basic(registry):
    """Test getting basic model info without capabilities."""
    model_info = registry.get_model_info("openai", "gpt-4o", "GPT-4o")
    
    assert model_info.provider_id == "openai"
    assert model_info.id == "gpt-4o"
    assert model_info.display_name == "GPT-4o"
    assert model_info.reasoning is None


def test_get_model_info_with_capabilities(registry, sample_capabilities):
    """Test getting model info with capabilities."""
    registry._capabilities_cache = sample_capabilities
    
    model_info = registry.get_model_info("openai", "gpt-4o", "GPT-4o")
    
    assert model_info.provider_id == "openai"
    assert model_info.reasoning is not None
    assert len(model_info.reasoning.options) == 3


def test_get_model_info_with_user_override(registry):
    """Test user override of capabilities."""
    override = ReasoningConfig(
        options=[ReasoningOption(id="low", label="Low")],
        default_option="low"
    )
    
    model_info = registry.get_model_info(
        "openai", "gpt-4o", "GPT-4o", user_override=override
    )
    
    assert model_info.reasoning is not None
    assert len(model_info.reasoning.options) == 1
    assert model_info.reasoning.default_option == "low"


def test_list_models(registry, sample_capabilities):
    """Test listing multiple models."""
    registry._capabilities_cache = sample_capabilities
    
    models = [
        ("openai", "gpt-4o", "GPT-4o"),
        ("openai", "gpt-3.5-turbo", "GPT-3.5 Turbo"),
    ]
    
    result = registry.list_models(models)
    
    assert len(result) == 2
    assert result[0].id == "gpt-4o"
    assert result[0].reasoning is not None
    assert result[1].id == "gpt-3.5-turbo"
    assert result[1].reasoning is None


def test_list_models_with_overrides(registry, sample_capabilities):
    """Test listing models with user overrides."""
    registry._capabilities_cache = sample_capabilities
    
    models = [("openai", "gpt-4o", "GPT-4o")]
    overrides = {
        "openai:gpt-4o": ReasoningConfig(
            options=[ReasoningOption(id="custom", label="Custom")]
        )
    }
    
    result = registry.list_models(models, user_overrides=overrides)
    
    assert len(result) == 1
    assert result[0].reasoning is not None
    assert len(result[0].reasoning.options) == 1
    assert result[0].reasoning.options[0].id == "custom"


def test_get_model_info_display_name_defaults_to_id(registry):
    """Test that display name defaults to model ID."""
    model_info = registry.get_model_info("openai", "gpt-4o")
    
    assert model_info.display_name == "gpt-4o"


def test_explicit_null_override_disables_catalog_capability(registry, sample_capabilities):
    registry._capabilities_cache = sample_capabilities
    result = registry.list_models([("openai", "gpt-4o", None)], {"openai:gpt-4o": None})
    assert result[0].reasoning is None


def test_empty_supported_controls_do_not_enable_effort(sample_capabilities):
    registry = ModelRegistry(Path("/tmp"), supported_controls=set())
    registry._capabilities_cache = sample_capabilities
    assert registry.get_model_info("openai", "gpt-4o").reasoning is None


def test_effort_and_toggle_are_combined_without_fabricating_levels(tmp_path):
    registry = ModelRegistry(tmp_path, supported_controls={'effort', 'toggle'})
    registry._capabilities_cache = {'alibaba-cn': {'models': {'example': {
        'reasoning': True,
        'reasoning_options': [{'type': 'toggle'}, {'type': 'effort', 'values': ['low', 'medium', 'xhigh']}],
    }}}}
    options = registry.get_model_info('alibaba-cn', 'example').reasoning.options
    assert [option.id for option in options] == ['off', 'low', 'medium', 'xhigh']
    registry._capabilities_cache['alibaba-cn']['models']['example']['reasoning_options'][1]['values'].insert(0, 'none')
    options = registry.get_model_info('alibaba-cn', 'example').reasoning.options
    assert [option.id for option in options] == ['none', 'low', 'medium', 'xhigh']


def test_v2_has_priority_and_preserves_declared_default(tmp_path):
    registry = ModelRegistry(tmp_path, supported_controls={'effort', 'toggle'})
    registry._capabilities_cache = {'p': {'models': {'m': {'reasoning': True, 'reasoning_options': [{'type': 'effort', 'values': ['medium']}]}}}}
    registry._v2_capabilities = {'p': {'models': {'m': {'capabilities': {'reasoning': {
        'supported': True, 'toggle': True, 'effort': ['low', 'high', 'max'], 'default': {'type': 'effort', 'value': 'high'}
    }}}}}}
    info = registry.get_model_info('p', 'm')
    assert info.reasoning_supported
    assert [option.id for option in info.reasoning.options] == ['off', 'low', 'high', 'max']
    assert info.reasoning.default_option == 'high'


def test_v2_support_without_control_does_not_invent_toggle(tmp_path):
    registry = ModelRegistry(tmp_path, supported_controls={'effort', 'toggle'})
    registry._v2_capabilities = {'p': {'models': {'m': {'capabilities': {'reasoning': {'supported': True}}}}}}
    info = registry.get_model_info('p', 'm')
    assert info.reasoning_supported
    assert info.reasoning is None


def test_missing_v2_model_falls_back_to_v1(tmp_path):
    registry = ModelRegistry(tmp_path, supported_controls={'effort'})
    registry._v2_capabilities = {'p': {'models': {}}}
    registry._capabilities_cache = {'p': {'models': {'m': {'reasoning': True, 'reasoning_options': [{'type': 'effort', 'values': ['low', 'high']}]}}}}
    info = registry.get_model_info('p', 'm')
    assert [option.id for option in info.reasoning.options] == ['low', 'high']


def test_malformed_v2_effort_falls_back_to_v1(tmp_path):
    registry = ModelRegistry(tmp_path, supported_controls={'effort'})
    registry._v2_capabilities = {'p': {'models': {'m': {'capabilities': {'reasoning': {'supported': True, 'effort': 'high'}}}}}}
    registry._capabilities_cache = {'p': {'models': {'m': {'reasoning': True, 'reasoning_options': [{'type': 'effort', 'values': ['low', 'high']}]}}}}
    info = registry.get_model_info('p', 'm')
    assert [option.id for option in info.reasoning.options] == ['low', 'high']


@pytest.mark.asyncio
async def test_force_refresh_uses_v1_on_v2_failure_then_returns_to_v2(tmp_path):
    from unittest.mock import AsyncMock, patch
    registry = ModelRegistry(tmp_path, supported_controls={'effort'})
    v2 = {'id': 'p', 'models': {'m': {'capabilities': {'reasoning': {'supported': True, 'effort': ['high']}}}}}
    v1 = {'p': {'models': {'m': {'reasoning': True, 'reasoning_options': [{'type': 'effort', 'values': ['low']}]}}}}
    with patch.object(registry.client, 'fetch_capabilities', new_callable=AsyncMock, side_effect=[v2, None, v1, v2]):
        assert await registry.load_capabilities(True, 'p', ['m'])
        assert [x.id for x in registry.get_model_info('p', 'm').reasoning.options] == ['high']
        assert await registry.load_capabilities(True, 'p', ['m'])
        assert [x.id for x in registry.get_model_info('p', 'm').reasoning.options] == ['low']
        assert await registry.load_capabilities(True, 'p', ['m'])
        assert [x.id for x in registry.get_model_info('p', 'm').reasoning.options] == ['high']
