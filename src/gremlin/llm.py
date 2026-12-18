"""Клиент NVIDIA NIM (OpenAI-совместимый API)."""

from __future__ import annotations

import asyncio
import logging
import time
from dataclasses import dataclass, field
from typing import Any

from openai import APIConnectionError, APIStatusError, AsyncOpenAI

from gremlin.config import LLMConfig

logger = logging.getLogger(__name__)

RETRYABLE_STATUS = {408, 409, 429, 500, 502, 503, 504}
MAX_TOOL_ROUNDS = 3


class LLMError(RuntimeError):
    """Модель недоступна или вернула мусор."""


@dataclass(slots=True)
class ToolCall:
    id: str
    name: str
    arguments: str


@dataclass(slots=True)
class LLMResult:
    text: str
    model: str
    prompt_tokens: int
    completion_tokens: int
    latency_ms: int
    fallback_used: bool = False
    tool_calls: list[ToolCall] = field(default_factory=list)
    used_tools: bool = False


ToolExecutor = Any  # async callable(name, arguments) -> str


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

    async def generate(
        self,
        messages: list[dict[str, Any]],
        *,
        tools: list[dict[str, Any]] | None = None,
        tool_executor: ToolExecutor | None = None,
    ) -> LLMResult:
        started = time.monotonic()
        conversation: list[dict[str, Any]] = list(messages)
        total_prompt = 0
        total_completion = 0
        last: LLMResult | None = None
        used_tools = False
        usable_tools = tools if tool_executor is not None else None

        for round_index in range(MAX_TOOL_ROUNDS + 1):
            result = await self._generate_once(conversation, started, tools=usable_tools)
            total_prompt += result.prompt_tokens
            total_completion += result.completion_tokens
            last = result

            if not result.tool_calls or tool_executor is None:
                if result.tool_calls and not result.text:
                    raise LLMError("model requested tool but no executor is set")
                result.prompt_tokens = total_prompt
                result.completion_tokens = total_completion
                result.latency_ms = int((time.monotonic() - started) * 1000)
                result.used_tools = used_tools
                return result

            if round_index >= MAX_TOOL_ROUNDS:
                break

            conversation.append(
                {
                    "role": "assistant",
                    "content": result.text or None,
                    "tool_calls": [
                        {
                            "id": call.id,
                            "type": "function",
                            "function": {"name": call.name, "arguments": call.arguments},
                        }
                        for call in result.tool_calls
                    ],
                }
            )
            for call in result.tool_calls:
                try:
                    output = await tool_executor(call.name, call.arguments)
                except Exception as exc:  # noqa: BLE001 - ошибку показываем модели
                    logger.exception("tool executor failed: %s", call.name)
                    output = f"ERROR: сбой выполнения инструмента: {exc}"
                conversation.append(
                    {"role": "tool", "tool_call_id": call.id, "content": str(output)}
                )
                used_tools = True

        if last is not None and last.text:
            last.used_tools = used_tools
            return last
        raise LLMError("model failed to produce an answer after tool calls")

    async def _generate_once(
        self,
        messages: list[dict[str, Any]],
        started: float,
        *,
        tools: list[dict[str, Any]] | None = None,
    ) -> LLMResult:
        try:
            return await self._call(
                self.config.model,
                messages,
                started,
                attempts=self.config.max_retries + 1,
                tools=tools,
            )
        except LLMError as primary_error:
            fallback = self.config.fallback_model
            if not fallback or fallback == self.config.model:
                raise
            logger.warning("primary model failed (%s), trying fallback %s", primary_error, fallback)
            return await self._call(
                fallback, messages, started, attempts=2, fallback=True, tools=tools
            )

    async def _call(
        self,
        model: str,
        messages: list[dict[str, Any]],
        started: float,
        *,
        attempts: int,
        fallback: bool = False,
        tools: list[dict[str, Any]] | None = None,
    ) -> LLMResult:
        last_error = "unknown error"

        for attempt in range(attempts):
            try:
                request_kwargs: dict[str, Any] = {
                    "model": model,
                    "messages": messages,
                    "temperature": self.config.temperature,
                    "max_tokens": self.config.max_tokens,
                    "stream": False,
                }
                if tools:
                    request_kwargs["tools"] = tools
                    request_kwargs["tool_choice"] = "auto"
                if self.config.disable_thinking:
                    request_kwargs["extra_body"] = {
                        "chat_template_kwargs": {"enable_thinking": False}
                    }
                response = await self._client.chat.completions.create(**request_kwargs)
                if not response.choices:
                    raise LLMError("empty choices")
                message = response.choices[0].message
                text = (message.content or "").strip()
                tool_calls = _extract_tool_calls(message)
                if not text and not tool_calls:
                    raise LLMError("empty response")

                usage = response.usage
                prompt_tokens = usage.prompt_tokens if usage else 0
                completion_tokens = usage.completion_tokens if usage else 0
                latency_ms = int((time.monotonic() - started) * 1000)
                logger.info(
                    "llm ok model=%s fallback=%s prompt=%s completion=%s latency_ms=%s tools=%s",
                    model,
                    fallback,
                    prompt_tokens,
                    completion_tokens,
                    latency_ms,
                    len(tool_calls),
                )
                return LLMResult(
                    text=text,
                    model=model,
                    prompt_tokens=prompt_tokens,
                    completion_tokens=completion_tokens,
                    latency_ms=latency_ms,
                    fallback_used=fallback,
                    tool_calls=tool_calls,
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


def _extract_tool_calls(message: Any) -> list[ToolCall]:
    result: list[ToolCall] = []
    for raw in getattr(message, "tool_calls", None) or []:
        function = getattr(raw, "function", None)
        name = getattr(function, "name", None)
        if not name:
            continue
        arguments = getattr(function, "arguments", "") or "{}"
        call_id = getattr(raw, "id", None) or f"call_{len(result)}"
        result.append(ToolCall(id=str(call_id), name=str(name), arguments=str(arguments)))
    return result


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
