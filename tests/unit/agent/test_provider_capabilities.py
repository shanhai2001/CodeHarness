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


def test_run_options_do_not_mutate_shared_provider():
    provider = OpenAIProvider(api_key="test", model="original")
    selected = provider.with_options("other", "high", True)
    params = {"temperature": 0.7}
    selected._apply_options(params)
    assert params == {"reasoning_effort": "high"}
    assert provider.model == "original"
    assert provider.reasoning_effort is None


def test_alibaba_reasoning_toggle_uses_vendor_extension():
    provider = OpenAIProvider(api_key="test", provider_id="alibaba-cn")
    assert provider.supported_reasoning_controls() == {"effort", "toggle"}
    for value, enabled in (("on", True), ("off", False)):
        params = {"temperature": 0.7}
        provider.with_options("model", value)._apply_options(params)
        assert params == {"temperature": 0.7, "extra_body": {"enable_thinking": enabled}}
    params = {"temperature": 0.7}
    provider.with_options("model", None)._apply_options(params)
    assert params == {"temperature": 0.7}


def test_alibaba_reasoning_effort_is_sent_as_effort():
    provider = OpenAIProvider(api_key='test', provider_id='alibaba-cn')
    for effort in ('none', 'low', 'medium', 'high', 'xhigh', 'max'):
        params = {'temperature': 0.7}
        provider.with_options('model', effort)._apply_options(params)
        assert params == {'reasoning_effort': effort}
