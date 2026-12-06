"""Tests for model capability overrides in config."""
import pytest
from pydantic import ValidationError

from codeharness.infrastructure.config import ModelCapabilityOverride, ModelConfig


def test_capability_override_basic():
    """Test basic capability override."""
    override = ModelCapabilityOverride(
        provider_id="openai",
        model_id="gpt-4o",
        reasoning_options=["low", "high"],
        default_reasoning="low"
    )
    
    assert override.provider_id == "openai"
    assert override.model_id == "gpt-4o"
    assert override.reasoning_options == ["low", "high"]
    assert override.default_reasoning == "low"


def test_capability_override_disable_control():
    """Test disabling reasoning control."""
    override = ModelCapabilityOverride(
        provider_id="openai",
        model_id="o1-preview",
        reasoning_options=None  # Disable control
    )
    
    assert override.reasoning_options is None


def test_capability_override_empty_options():
    """Test empty options list."""
    override = ModelCapabilityOverride(
        provider_id="openai",
        model_id="test-model",
        reasoning_options=[]  # Show control but no options
    )
    
    assert override.reasoning_options == []


def test_capability_override_duplicate_options():
    """Test duplicate options validation."""
    with pytest.raises(ValidationError, match="must be unique"):
        ModelCapabilityOverride(
            provider_id="openai",
            model_id="test-model",
            reasoning_options=["low", "high", "low"]  # Duplicate
        )


def test_model_config_with_overrides():
    """Test ModelConfig with capability overrides."""
    config = ModelConfig(
        capability_overrides=[
            ModelCapabilityOverride(
                provider_id="openai",
                model_id="gpt-4o",
                reasoning_options=["low", "medium", "high"]
            ),
            ModelCapabilityOverride(
                provider_id="openai",
                model_id="o1-preview",
                reasoning_options=None
            )
        ]
    )
    
    assert len(config.capability_overrides) == 2
    assert config.capability_overrides[0].model_id == "gpt-4o"
    assert config.capability_overrides[1].reasoning_options is None


def test_model_config_duplicate_overrides():
    """Test duplicate override validation."""
    with pytest.raises(ValidationError, match="unique provider:model combinations"):
        ModelConfig(
            capability_overrides=[
                ModelCapabilityOverride(
                    provider_id="openai",
                    model_id="gpt-4o",
                    reasoning_options=["low"]
                ),
                ModelCapabilityOverride(
                    provider_id="openai",
                    model_id="gpt-4o",  # Duplicate
                    reasoning_options=["high"]
                )
            ]
        )


def test_model_config_different_providers_same_model():
    """Test same model ID from different providers is allowed."""
    config = ModelConfig(
        capability_overrides=[
            ModelCapabilityOverride(
                provider_id="openai",
                model_id="gpt-4",
                reasoning_options=["low"]
            ),
            ModelCapabilityOverride(
                provider_id="anthropic",
                model_id="gpt-4",  # Same model ID, different provider
                reasoning_options=["high"]
            )
        ]
    )
    
    assert len(config.capability_overrides) == 2


def test_invalid_default_rejected():
    with pytest.raises(ValidationError, match="Default reasoning"):
        ModelCapabilityOverride(provider_id="openai", model_id="model", reasoning_options=["low"], default_reasoning="high")
