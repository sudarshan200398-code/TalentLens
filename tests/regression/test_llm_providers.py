"""Chat client factory: Groq is wired through the OpenAI-compatible client."""

import dataclasses

import pytest

from hr_agent.agents.llm_clients import build_chat_client
from hr_agent.config import Settings


def test_groq_provider_uses_groq_endpoint_and_model():
    s = dataclasses.replace(Settings(), llm_provider="groq", groq_api_key="gsk_test_not_real")
    client = build_chat_client(s)
    assert "api.groq.com/openai/v1" in str(client.client.base_url)
    assert client.model == "llama-3.3-70b-versatile"


def test_groq_provider_requires_key():
    with pytest.raises(RuntimeError, match="GROQ_API_KEY"):
        build_chat_client(dataclasses.replace(Settings(), llm_provider="groq", groq_api_key=None))
