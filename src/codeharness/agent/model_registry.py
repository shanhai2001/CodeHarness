"""Model capability registry with Models.dev integration."""
import logging
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from codeharness.agent.models_dev_client import ModelsDevClient, valid_v2_reasoning

logger = logging.getLogger(__name__)


@dataclass
class ReasoningOption:
    """A single reasoning option (e.g., low, medium, high)."""

    id: str
    label: str


@dataclass
class ReasoningConfig:
    """Reasoning configuration for a model."""

    options: list[ReasoningOption]
    default_option: str | None = None


@dataclass
class ModelInfo:
    """Complete model information including capabilities."""

    provider_id: str
    id: str
    display_name: str
    reasoning: ReasoningConfig | None = None
    reasoning_supported: bool = False


class ModelRegistry:
    """Registry for model capabilities."""

    def __init__(
        self,
        cache_dir: Path,
        supported_controls: set[str] | None = None,
    ) -> None:
        """
        Initialize model registry.

        Args:
            cache_dir: Directory for Models.dev cache
            supported_controls: Set of supported control types (e.g., {"effort", "toggle"})
        """
        self.client = ModelsDevClient(cache_dir)
        self.supported_controls = {"effort"} if supported_controls is None else supported_controls
        self._capabilities_cache: dict[str, Any] | None = None
        self._v2_capabilities: dict[str, Any] = {}
        self._v1_fallback_models: set[str] = set()

    async def load_capabilities(self, force_refresh: bool = False, provider_id: str | None = None, model_ids: list[str] | None = None) -> bool:
        """
        Load model capabilities from Models.dev.

        Args:
            force_refresh: Force fetch from API
        """
        success = True
        if provider_id and force_refresh:
            success = await self.client.ensure_models(provider_id, model_ids or [], force_refresh=True)
        self._capabilities_cache = await self.client.get_capabilities(False if provider_id else force_refresh)
        if provider_id:
            cache = self.client.load_v2_provider(provider_id)
            self._v2_capabilities = {provider_id: cache["data"]} if cache else {}
            markers = cache.get("v1_fallback_models", []) if cache else []
            self._v1_fallback_models = set(markers) if isinstance(markers, list) and all(isinstance(item, str) for item in markers) else set()
        return success

    def _parse_reasoning_options(
        self, provider_id: str, model_id: str
    ) -> ReasoningConfig | None:
        """
        Parse reasoning options for a specific model from Models.dev data.

        Args:
            provider_id: Provider identifier (e.g., "openai")
            model_id: Model identifier (e.g., "gpt-4o")

        Returns:
            ReasoningConfig or None if no options available
        """
        v2_provider = self._v2_capabilities.get(provider_id, {})
        v2_model = v2_provider.get("models", {}).get(model_id, {})
        capability = v2_model.get("capabilities", {}).get("reasoning") if isinstance(v2_model, dict) and isinstance(v2_model.get("capabilities"), dict) else None
        if model_id not in self._v1_fallback_models and valid_v2_reasoning(capability):
            if not capability["supported"]:
                return None
            entries = []
            if capability.get("toggle") is True:
                entries.append({"type": "toggle"})
            effort = capability.get("effort")
            if isinstance(effort, list):
                entries.append({"type": "effort", "values": effort})
            result = self._parse_entries(entries)
            default = capability.get("default")
            if result and isinstance(default, dict):
                default_value = default.get("value")
                if default.get("type") == "toggle" and isinstance(default_value, bool):
                    default_value = "on" if default_value else "off"
                if isinstance(default_value, str) and any(option.id == default_value for option in result.options):
                    result.default_option = default_value
            return result

        # Navigate to provider.models.model_id
        provider_data = (self._capabilities_cache or {}).get(provider_id)
        if not isinstance(provider_data, dict):
            return None

        models = provider_data.get("models")
        if not isinstance(models, dict):
            return None

        model_data = models.get(model_id)
        if not isinstance(model_data, dict):
            return None

        # Check reasoning capability
        has_reasoning = model_data.get("reasoning")
        reasoning_options = model_data.get("reasoning_options")

        if not has_reasoning or not isinstance(reasoning_options, list):
            return None

        return self._parse_entries(reasoning_options)

    def _parse_entries(self, reasoning_options: list) -> ReasoningConfig | None:
        # Parse reasoning_options array
        all_options: list[ReasoningOption] = []

        for option_data in reasoning_options:
            if not isinstance(option_data, dict):
                continue

            option_type = option_data.get("type")
            if option_type not in self.supported_controls:
                # Skip unsupported control types
                logger.debug("Skipping unsupported reasoning control type '%s'", option_type)
                continue

            if option_type == "effort":
                # Parse effort levels
                values = option_data.get("values")
                if not isinstance(values, list):
                    continue

                for value in values:
                    if isinstance(value, str) and value:
                        all_options.append(
                            ReasoningOption(id=value, label=value.capitalize())
                        )

            elif option_type == "toggle":
                # Parse on/off toggle
                # Only expose if adapter explicitly supports toggle
                if "toggle" in self.supported_controls:
                    all_options.append(ReasoningOption(id="on", label="开启"))
                    all_options.append(ReasoningOption(id="off", label="关闭"))

            # Note: type "budget_tokens" is intentionally ignored per design doc

        effort_options = [option for option in all_options if option.id not in {"on", "off"}]
        if effort_options:
            # A toggle can provide an off state alongside effort levels, but "on" is redundant.
            all_options = ([option for option in all_options if option.id == "off"]
                           if not any(option.id == "none" for option in effort_options) else []) + effort_options
        if not all_options:
            return None

        return ReasoningConfig(options=all_options, default_option=None)

    def get_model_info(
        self,
        provider_id: str,
        model_id: str,
        display_name: str | None = None,
        user_override: ReasoningConfig | None = None,
    ) -> ModelInfo:
        """
        Get complete model information.

        Args:
            provider_id: Provider identifier
            model_id: Model identifier
            display_name: Display name (defaults to model_id)
            user_override: User-configured reasoning override

        Returns:
            ModelInfo with capabilities
        """
        # Use user override if provided
        if user_override is not None:
            reasoning = user_override
        else:
            # Parse from Models.dev
            reasoning = self._parse_reasoning_options(provider_id, model_id)

        v2_model = self._v2_capabilities.get(provider_id, {}).get("models", {}).get(model_id, {})
        capabilities = v2_model.get("capabilities", {}) if isinstance(v2_model, dict) else {}
        v2_reasoning = capabilities.get("reasoning") if isinstance(capabilities, dict) else None
        if model_id not in self._v1_fallback_models and valid_v2_reasoning(v2_reasoning):
            supported = v2_reasoning["supported"]
        else:
            v1_provider = (self._capabilities_cache or {}).get(provider_id, {})
            v1_model = v1_provider.get("models", {}).get(model_id, {}) if isinstance(v1_provider, dict) else {}
            supported = bool(v1_model.get("reasoning")) if isinstance(v1_model, dict) else False
        return ModelInfo(
            provider_id=provider_id,
            id=model_id,
            display_name=display_name or model_id,
            reasoning=reasoning,
            reasoning_supported=supported,
        )

    def has_model_metadata(self, provider_id: str, model_id: str) -> bool:
        """Return whether Models.dev returned a record for this exact model."""
        v2_model = self._v2_capabilities.get(provider_id, {}).get("models", {}).get(model_id)
        if isinstance(v2_model, dict):
            return True
        provider = (self._capabilities_cache or {}).get(provider_id)
        return isinstance(provider, dict) and isinstance(provider.get("models"), dict) and isinstance(
            provider.get("models").get(model_id), dict
        )

    def get_model_metadata(self, provider_id: str, model_id: str) -> dict[str, Any]:
        """Return normalized non-reasoning metadata for persistence."""
        v2_model = self._v2_capabilities.get(provider_id, {}).get("models", {}).get(model_id)
        v1_provider = (self._capabilities_cache or {}).get(provider_id, {})
        v1_model = (
            v1_provider.get("models", {}).get(model_id)
            if isinstance(v1_provider, dict)
            else None
        )
        raw = v2_model if isinstance(v2_model, dict) else v1_model
        if not isinstance(raw, dict):
            return {}
        capabilities = raw.get("capabilities") if isinstance(raw.get("capabilities"), dict) else {}
        limit = raw.get("limit") if isinstance(raw.get("limit"), dict) else {}
        metadata: dict[str, Any] = {}
        if isinstance(raw.get("type"), str):
            metadata["type"] = raw["type"]
        if isinstance(raw.get("name"), str):
            metadata["name"] = raw["name"]
        if isinstance(limit.get("context"), int):
            metadata["context_window"] = limit["context"]
        if isinstance(limit.get("output"), int):
            metadata["max_output_tokens"] = limit["output"]
        raw_modalities = raw.get("modalities") if isinstance(raw.get("modalities"), dict) else {}
        for field in ("input", "output"):
            modalities = raw.get(f"{field}_modalities", raw_modalities.get(field))
            if isinstance(modalities, list):
                metadata[f"{field}_modalities"] = modalities
        tools = capabilities.get("tools")
        tool_supported = (
            tools.get("supported")
            if isinstance(tools, dict)
            else raw.get("tool_call")
        )
        if isinstance(tool_supported, bool):
            metadata["tool_call"] = tool_supported
        for field in ("structured_output", "temperature"):
            value = capabilities.get(field, raw.get(field))
            if isinstance(value, bool):
                metadata[field] = value
        if isinstance(raw.get("cost"), dict):
            metadata["cost"] = raw["cost"]
        return metadata

    def list_models(
        self,
        models: list[tuple[str, str, str | None]],  # [(provider_id, model_id, display_name)]
        user_overrides: dict[str, ReasoningConfig | None] | None = None,
    ) -> list[ModelInfo]:
        """
        Get information for multiple models.

        Args:
            models: List of (provider_id, model_id, display_name) tuples
            user_overrides: Dict mapping "provider_id:model_id" to ReasoningConfig

        Returns:
            List of ModelInfo
        """
        user_overrides = user_overrides or {}
        result = []

        for provider_id, model_id, display_name in models:
            override_key = f"{provider_id}:{model_id}"
            model_info = self.get_model_info(provider_id, model_id, display_name)
            if override_key in user_overrides:
                model_info.reasoning = user_overrides[override_key]
            result.append(model_info)

        return result
