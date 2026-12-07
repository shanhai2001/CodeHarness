"""Tests for provider capability declaration."""
from codeharness.agent.model import ModelMessage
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


def test_build_request_exposes_complete_trace_payload():
    provider = OpenAIProvider(
        api_key="test",
        model="model-a",
        provider_id="alibaba-cn",
    ).with_options("model-b", None)

    request = provider.build_request(
        [ModelMessage(role="user", content="hello")],
        [{"type": "function", "function": {"name": "read_file"}}],
        temperature=0.3,
        max_tokens=512,
        stream=True,
    )

    assert request["model"] == "model-b"
    assert request["messages"] == [{"role": "user", "content": "hello"}]
    assert request["tools"] == [{"type": "function", "function": {"name": "read_file"}}]
    assert request["temperature"] == 0.3
    assert request["max_tokens"] == 512
    assert "reasoning_effort" not in request
    assert request["tool_choice"] == "auto"
    assert request["stream"] is True
