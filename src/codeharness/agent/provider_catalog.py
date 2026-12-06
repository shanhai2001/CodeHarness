"""Implemented provider presets for the local settings UI."""
from dataclasses import asdict, dataclass


@dataclass(frozen=True)
class ProviderPreset:
    id: str
    name: str
    description: str
    base_url: str
    api_format: str
    auth_type: str
    metadata_provider_id: str | None
    reasoning_controls: tuple[str, ...]

    def as_dict(self) -> dict:
        value = asdict(self)
        value["reasoning_controls"] = list(self.reasoning_controls)
        return value


PROVIDER_PRESETS = (
    ProviderPreset(
        id="openai",
        name="OpenAI",
        description="OpenAI 官方 API",
        base_url="https://api.openai.com/v1",
        api_format="openai-chat",
        auth_type="bearer",
        metadata_provider_id="openai",
        reasoning_controls=("effort",),
    ),
    ProviderPreset(
        id="alibaba-cn",
        name="阿里云百炼",
        description="DashScope OpenAI 兼容接口",
        base_url="https://dashscope.aliyuncs.com/compatible-mode/v1",
        api_format="openai-chat",
        auth_type="bearer",
        metadata_provider_id="alibaba-cn",
        reasoning_controls=("effort", "toggle"),
    ),
    ProviderPreset(
        id="deepseek",
        name="DeepSeek",
        description="DeepSeek OpenAI 兼容接口",
        base_url="https://api.deepseek.com/v1",
        api_format="openai-chat",
        auth_type="bearer",
        metadata_provider_id="deepseek",
        reasoning_controls=("effort",),
    ),
    ProviderPreset(
        id="openrouter",
        name="OpenRouter",
        description="统一模型路由接口",
        base_url="https://openrouter.ai/api/v1",
        api_format="openai-chat",
        auth_type="bearer",
        metadata_provider_id="openrouter",
        reasoning_controls=("effort",),
    ),
    ProviderPreset(
        id="ollama",
        name="Ollama",
        description="本机 Ollama OpenAI 兼容接口",
        base_url="http://127.0.0.1:11434/v1",
        api_format="openai-chat",
        auth_type="none",
        metadata_provider_id="ollama",
        reasoning_controls=("effort",),
    ),
)


def get_provider_preset(preset_id: str | None) -> ProviderPreset | None:
    if preset_id is None:
        return None
    return next((preset for preset in PROVIDER_PRESETS if preset.id == preset_id), None)
