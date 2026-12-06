"""Tests for provider capability declaration."""
import pytest

from codeharness.agent.openai_provider import OpenAIProvider


def test_openai_provider_supported_controls():
    """Test OpenAI provider declares supported reasoning controls."""
    provider = OpenAIProvider(api_key="test-key", model="gpt-4o")
    
    controls = provider.supported_reasoning_controls()
    
    assert isinstance(controls, set)
    assert "effort" in controls
    assert "toggle" not in controls  # OpenAI doesn't support toggle


def test_openai_provider_only_effort():
    """Test OpenAI provider only supports effort control."""
    provider = OpenAIProvider(api_key="test-key")
    
    controls = provider.supported_reasoning_controls()
    
    assert controls == {"effort"}
