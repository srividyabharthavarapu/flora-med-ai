"""DeepSeek chat client (OpenAI-compatible wire protocol)."""
from __future__ import annotations

import logging
from typing import Any

from openai import AsyncOpenAI

from .config import get_settings

logger = logging.getLogger(__name__)


class DeepSeekClient:
    """Thin async wrapper around DeepSeek's OpenAI-compatible API."""

    def __init__(self) -> None:
        s = get_settings()
        if not s.deepseek_api_key:
            logger.warning("DEEPSEEK_API_KEY is empty; LLM calls will fail until it is set.")
        self._client = AsyncOpenAI(api_key=s.deepseek_api_key, base_url=s.deepseek_base_url)
        self._model = s.deepseek_model
        self._temperature = s.llm_temperature
        self._max_tokens = s.llm_max_tokens

    @property
    def model(self) -> str:
        return self._model

    async def chat(
        self,
        messages: list[dict[str, str]],
        tools: list[dict[str, Any]] | None = None,
    ) -> Any:
        """Single chat completion. Returns the raw OpenAI message object.

        When `tools` is provided the model may return tool_calls that the caller
        (the agent orchestrator) is responsible for executing and feeding back.
        """
        kwargs: dict[str, Any] = {
            "model": self._model,
            "messages": messages,
            "temperature": self._temperature,
            "max_tokens": self._max_tokens,
        }
        if tools:
            kwargs["tools"] = tools
            kwargs["tool_choice"] = "auto"
        resp = await self._client.chat.completions.create(**kwargs)
        return resp.choices[0].message

    async def aclose(self) -> None:
        await self._client.close()
