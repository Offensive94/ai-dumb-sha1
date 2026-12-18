"""Клиент NVIDIA NIM (OpenAI-совместимый API)."""

from __future__ import annotations

import asyncio
import logging
import time
from dataclasses import dataclass

from openai import APIConnectionError, APIStatusError, AsyncOpenAI

from gremlin.config import LLMConfig

logger = logging.getLogger(__name__)

RETRYABLE_STATUS = {408, 409, 429, 500, 502, 503, 504}


class LLMError(RuntimeError):
    """Модель недоступна или вернула мусор."""


@dataclass(slots=True)
class LLMResult:
    text: str
    model: str
    prompt_tokens: int
    completion_tokens: int
    latency_ms: int
    fallback_used: bool = False


class LLMClient:
    def __init__(self, config: LLMConfig, api_key: str) -> None:
        self.config = config
        self._client = AsyncOpenAI(
            base_url=config.base_url,
            api_key=api_key,
            timeout=config.timeout_seconds,
            max_retries=0,
        )

    async def close(self) -> None:
        await self._client.close()

    async def generate(self, messages: list[dict[str, str]]) -> LLMResult:
        started = time.monotonic()
        try:
            return await self._call(
                self.config.model,
                messages,
                started,
                attempts=self.config.max_retries + 1,
            )
        except LLMError as primary_error:
            fallback = self.config.fallback_model
            if not fallback or fallback == self.config.model:
                raise
            logger.warning("primary model failed (%s), trying fallback %s", primary_error, fallback)
            return await self._call(fallback, messages, started, attempts=2, fallback=True)

    async def _call(
        self,
        model: str,
        messages: list[dict[str, str]],
        started: float,
        *,
        attempts: int,
        fallback: bool = False,
    ) -> LLMResult:
        last_error = "unknown error"

        for attempt in range(attempts):
            try:
                request_kwargs: dict[str, object] = {
                    "model": model,
                    "messages": messages,
                    "temperature": self.config.temperature,
                    "max_tokens": self.config.max_tokens,
                    "stream": False,
                }
                if self.config.disable_thinking:
                    request_kwargs["extra_body"] = {
                        "chat_template_kwargs": {"enable_thinking": False}
                    }
                response = await self._client.chat.completions.create(**request_kwargs)
                if not response.choices:
                    raise LLMError("empty choices")
                text = (response.choices[0].message.content or "").strip()
                if not text:
                    raise LLMError("empty response")

                usage = response.usage
                latency_ms = int((time.monotonic() - started) * 1000)
                logger.info(
                    "llm ok model=%s fallback=%s prompt=%s completion=%s latency_ms=%s",
                    model,
                    fallback,
                    usage.prompt_tokens if usage else 0,
                    usage.completion_tokens if usage else 0,
                    latency_ms,
                )
                return LLMResult(
                    text=text,
                    model=model,
                    prompt_tokens=usage.prompt_tokens if usage else 0,
                    completion_tokens=usage.completion_tokens if usage else 0,
                    latency_ms=latency_ms,
                    fallback_used=fallback,
                )
            except APIConnectionError as exc:  # включает таймауты
                last_error = f"{type(exc).__name__}: {exc}"
                logger.warning(
                    "llm connection error model=%s attempt=%s: %s", model, attempt + 1, last_error
                )
            except APIStatusError as exc:
                last_error = f"HTTP {exc.status_code}: {_error_detail(exc)}"
                if exc.status_code not in RETRYABLE_STATUS:
                    raise LLMError(f"NVIDIA API {last_error}") from exc
                logger.warning(
                    "llm status error model=%s attempt=%s %s",
                    model,
                    attempt + 1,
                    last_error,
                )
            except LLMError:
                raise

            if attempt + 1 < attempts:
                await asyncio.sleep(min(1.0 * (2**attempt), 6.0))

        raise LLMError(f"LLM request failed after {attempts} attempts: {last_error}")


def _error_detail(exc: APIStatusError) -> str:
    """Достать человекочитаемую причину из тела ответа NVIDIA."""
    body = getattr(exc, "body", None)
    if body is None:
        response = getattr(exc, "response", None)
        body = getattr(response, "text", "")
    if isinstance(body, dict):
        body = body.get("detail") or body.get("message") or body
    text = str(body).strip().replace("\n", " ")
    return text[:240] or "no details"
