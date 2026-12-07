"""Build the database-configured, process-local long-term memory runtime."""
import math
from contextlib import suppress
from dataclasses import dataclass, replace
from pathlib import Path

from openai import (
    APIConnectionError,
    APIStatusError,
    APITimeoutError,
    AsyncOpenAI,
    AuthenticationError,
    RateLimitError,
)
from sqlalchemy.ext.asyncio import AsyncSession

from codeharness.context.mem0_adapter import (
    Mem0Config,
    Mem0MemoryAdapter,
    get_mem0_adapter,
)
from codeharness.context.memory import MemoryService
from codeharness.infrastructure.credentials import LocalCredentialStore
from codeharness.infrastructure.models import (
    ConfiguredModel,
    MemorySettings,
    ModelProvider,
)
from codeharness.infrastructure.repositories.memory import (
    MemoryRepository,
    MemorySettingsRepository,
)
from codeharness.infrastructure.repositories.provider import (
    ModelConfigurationRepository,
    ProviderRepository,
)
from codeharness.observability import annotate, traced_span


class MemoryConfigurationError(ValueError):
    """Persisted memory settings cannot produce a usable backend."""


_NON_CHAT_MODEL_MARKERS = (
    "embedding",
    "rerank",
    "image",
    "audio",
    "speech",
    "tts",
    "asr",
    "ocr",
    "video",
    "livetranslate",
    "realtime",
    "z-image",
)


def is_embedding_model(model: ConfiguredModel) -> bool:
    """Return whether persisted metadata identifies an embedding model."""
    metadata = model.metadata or {}
    model_type = str(metadata.get("type") or "").lower()
    identifier = model.model_id.lower()
    if model_type:
        return model_type == "embedding"
    return "embedding" in identifier and "rerank" not in identifier


def is_chat_completion_model(model: ConfiguredModel) -> bool:
    """Return whether a model can serve Mem0's chat-completion extraction."""
    metadata = model.metadata or {}
    model_type = str(metadata.get("type") or "").lower()
    if model_type:
        return model_type == "chat"
    if is_embedding_model(model):
        return False
    identifier = model.model_id.lower()
    if any(marker in identifier for marker in _NON_CHAT_MODEL_MARKERS):
        return False
    max_output_tokens = metadata.get("max_output_tokens")
    return not (isinstance(max_output_tokens, int) and max_output_tokens <= 0)


@dataclass(frozen=True)
class MemoryRuntime:
    """One configured MemoryService and its optional embedded backend."""

    settings: MemorySettings
    service: MemoryService
    backend: Mem0MemoryAdapter | None
    config: Mem0Config | None
    embedding_model: ConfiguredModel | None
    extraction_model: ConfiguredModel | None


async def _resolve_model_connection(
    session: AsyncSession,
    data_dir: Path,
    model: ConfiguredModel,
    *,
    purpose: str,
) -> tuple[ModelProvider, str]:
    provider = await ProviderRepository(session).get(model.provider_id)
    if provider is None or not provider.enabled:
        raise MemoryConfigurationError(f"{purpose}模型对应的供应商不可用")
    if provider.api_format != "openai-chat":
        raise MemoryConfigurationError(f"{purpose}模型仅支持 OpenAI 兼容协议")
    stored = LocalCredentialStore(data_dir).get(provider.id)
    if stored["headers"]:
        raise MemoryConfigurationError(
            f"{purpose}模型暂不支持自定义请求头；请使用 API Key 认证"
        )
    if provider.auth_type == "bearer" and not stored["api_key"]:
        raise MemoryConfigurationError(f"{provider.name} 尚未配置 API Key")
    return provider, stored["api_key"]


async def detect_embedding_dimensions(
    session: AsyncSession,
    data_dir: Path,
    embedding_model_config_id: str,
) -> int:
    """Call a configured embedding model with a minimal input and return its
    actual vector length.

    Models.dev does not expose a stable dimension field for embedding models.
    A real response is the authoritative source and also verifies credentials,
    endpoint compatibility and model availability.
    """
    model = await ModelConfigurationRepository(session).get(
        embedding_model_config_id
    )
    if model is None or not model.enabled:
        raise MemoryConfigurationError("所选 Embedding 模型不可用")
    if not is_embedding_model(model):
        raise MemoryConfigurationError("所选模型不是 Embedding 模型")
    provider, api_key = await _resolve_model_connection(
        session,
        data_dir,
        model,
        purpose="Embedding",
    )
    with traced_span(
        "embedding.generate",
        "EMBEDDING",
        error_code="EMBEDDING_FAILED",
    ) as span:
        annotate(
            span,
            **{
                "codeharness.embedding.model.id": model.model_id,
                "codeharness.embedding.batch_size": 1,
            },
        )
        client = AsyncOpenAI(
            api_key=api_key or "not-needed",
            base_url=provider.base_url,
            max_retries=0,
            timeout=20.0,
        )
        try:
            response = await client.embeddings.create(
                model=model.model_id,
                input="test",
            )
        except APITimeoutError as error:
            raise MemoryConfigurationError("Embedding 检测超时，请稍后重试") from error
        except AuthenticationError as error:
            raise MemoryConfigurationError(
                "Embedding 模型认证失败，请检查供应商 API Key"
            ) from error
        except RateLimitError as error:
            raise MemoryConfigurationError(
                "Embedding 模型请求受到限流，请稍后重试"
            ) from error
        except APIConnectionError as error:
            raise MemoryConfigurationError(
                "无法连接 Embedding 模型，请检查供应商地址和网络"
            ) from error
        except APIStatusError as error:
            raise MemoryConfigurationError(
                f"Embedding 检测失败（HTTP {error.status_code}）"
            ) from error
        except Exception as error:
            raise MemoryConfigurationError("Embedding 检测失败") from error
        finally:
            with suppress(Exception):
                await client.close()

        data = getattr(response, "data", None)
        vector = getattr(data[0], "embedding", None) if isinstance(data, list) and data else None
        if not isinstance(vector, list) or not vector:
            raise MemoryConfigurationError("Embedding 模型没有返回有效向量")
        if not all(
            isinstance(value, (int, float))
            and not isinstance(value, bool)
            and math.isfinite(float(value))
            for value in vector
        ):
            raise MemoryConfigurationError("Embedding 模型返回的向量格式无效")
        dimensions = len(vector)
        if not 1 <= dimensions <= 8192:
            raise MemoryConfigurationError(
                f"Embedding 向量维度 {dimensions} 超出支持的 1 到 8192 范围"
            )
        annotate(
            span,
            **{
                "codeharness.embedding.dimension": dimensions,
                "codeharness.outcome": "success",
            },
        )
        return dimensions


async def build_memory_runtime(
    session: AsyncSession,
    data_dir: Path,
    *,
    require_enabled: bool = False,
) -> MemoryRuntime:
    """Resolve memory settings exclusively from the application database."""
    repository = MemoryRepository(session)
    settings_repo = MemorySettingsRepository(session)
    settings = await settings_repo.get()
    if not settings.enabled:
        if require_enabled:
            raise MemoryConfigurationError("长期记忆尚未启用")
        return MemoryRuntime(
            settings=settings,
            service=MemoryService(
                repository,
                user_scope_id=settings.user_scope_id,
            ),
            backend=None,
            config=None,
            embedding_model=None,
            extraction_model=None,
        )

    if not settings.embedding_model_config_id:
        raise MemoryConfigurationError("启用长期记忆前必须选择 Embedding 模型")
    if settings.embedding_dimensions is None or not (
        1 <= settings.embedding_dimensions <= 8192
    ):
        raise MemoryConfigurationError("Embedding 维度必须在 1 到 8192 之间")

    model_repo = ModelConfigurationRepository(session)
    embedding_model = await model_repo.get(settings.embedding_model_config_id)
    if embedding_model is None or not embedding_model.enabled:
        raise MemoryConfigurationError("所选 Embedding 模型不可用")
    if not is_embedding_model(embedding_model):
        raise MemoryConfigurationError("所选模型不是 Embedding 模型")

    extraction_model: ConfiguredModel | None = None
    if settings.extraction_model_config_id:
        extraction_model = await model_repo.get(
            settings.extraction_model_config_id
        )
        if extraction_model is None or not extraction_model.enabled:
            raise MemoryConfigurationError("所选记忆提取模型不可用")
    else:
        extraction_model = await model_repo.get_default()
        if extraction_model is None or not extraction_model.enabled:
            raise MemoryConfigurationError("没有可用于记忆提取的模型")
    if not is_chat_completion_model(extraction_model):
        raise MemoryConfigurationError("所选记忆提取模型不是对话模型")

    embedding_provider, embedding_api_key = await _resolve_model_connection(
        session,
        data_dir,
        embedding_model,
        purpose="Embedding",
    )
    extraction_provider, extraction_api_key = await _resolve_model_connection(
        session,
        data_dir,
        extraction_model,
        purpose="记忆提取",
    )
    base_config = Mem0Config(
        embedding_model=embedding_model.model_id,
        embedding_dimensions=settings.embedding_dimensions,
        embedding_api_key=embedding_api_key,
        embedding_base_url=embedding_provider.base_url,
        llm_model=extraction_model.model_id,
        llm_api_key=extraction_api_key,
        llm_base_url=extraction_provider.base_url,
        qdrant_path=data_dir / "memory" / "qdrant",
        history_db_path=data_dir / "memory" / "history.db",
    )
    config = replace(
        base_config,
        collection_name=f"codeharness_{base_config.embedding_fingerprint[:24]}",
    )
    backend = get_mem0_adapter(config)
    service = MemoryService(
        repository,
        backend=backend,
        user_scope_id=settings.user_scope_id,
        embedding_fingerprint=config.embedding_fingerprint,
    )
    return MemoryRuntime(
        settings=settings,
        service=service,
        backend=backend,
        config=config,
        embedding_model=embedding_model,
        extraction_model=extraction_model,
    )
