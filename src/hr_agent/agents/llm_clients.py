"""Chat client factory.

* ``local`` (default) - :class:`LocalPlannerChatClient`, offline and deterministic.
* ``azure_openai`` - Azure OpenAI via ``agent-framework-openai``. Uses Entra ID
  (``DefaultAzureCredential``) when no API key is set, per Microsoft security guidance.
* ``openai`` - OpenAI API.
"""

from __future__ import annotations

from typing import Any

from ..config import Settings
from .local_client import LocalPlannerChatClient


def build_chat_client(settings: Settings) -> Any:
    provider = settings.llm_provider.lower()
    if provider == "local":
        return LocalPlannerChatClient()
    from agent_framework.openai import OpenAIChatCompletionClient  # optional extra

    if provider == "azure_openai":
        if not (settings.azure_openai_endpoint and settings.azure_openai_deployment):
            raise RuntimeError("AZURE_OPENAI_ENDPOINT and AZURE_OPENAI_DEPLOYMENT are required for azure_openai")
        kwargs: dict[str, Any] = {
            "model": settings.azure_openai_deployment,
            "azure_endpoint": settings.azure_openai_endpoint,
            "api_version": settings.azure_openai_api_version,
        }
        if settings.azure_openai_api_key:
            kwargs["api_key"] = settings.azure_openai_api_key
        else:
            from azure.identity import DefaultAzureCredential  # type: ignore[import-not-found]

            kwargs["credential"] = DefaultAzureCredential()
        return OpenAIChatCompletionClient(**kwargs)
    if provider == "openai":
        if not settings.openai_api_key:
            raise RuntimeError("OPENAI_API_KEY is required for provider openai")
        return OpenAIChatCompletionClient(model=settings.openai_model, api_key=settings.openai_api_key)
    raise ValueError(f"Unknown HR_LLM_PROVIDER '{settings.llm_provider}'")
