"""Model capability registry with Models.dev integration."""
import logging
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from codeharness.agent.models_dev_client import ModelsDevClient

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

    async def load_capabilities(self, force_refresh: bool = False) -> None:
        """
        Load model capabilities from Models.dev.

        Args:
            force_refresh: Force fetch from API
        """
        self._capabilities_cache = await self.client.get_capabilities(force_refresh)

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
        if self._capabilities_cache is None:
            return None

        # Navigate to provider.models.model_id
        provider_data = self._capabilities_cache.get(provider_id)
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

        # Parse reasoning_options array
        all_options: list[ReasoningOption] = []

        for option_data in reasoning_options:
            if not isinstance(option_data, dict):
                continue

            option_type = option_data.get("type")
            if option_type not in self.supported_controls:
                # Skip unsupported control types
                logger.debug(
                    "Skipping unsupported reasoning control type '%s' for %s:%s",
                    option_type,
                    provider_id,
                    model_id,
                )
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

        return ModelInfo(
            provider_id=provider_id,
            id=model_id,
            display_name=display_name or model_id,
            reasoning=reasoning,
        )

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
