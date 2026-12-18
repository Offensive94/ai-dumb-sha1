from __future__ import annotations

from types import SimpleNamespace

from gremlin.config import LLMConfig
from gremlin.llm import LLMClient


class _FakeCompletions:
    def __init__(self) -> None:
        self.kwargs: dict[str, object] = {}

    async def create(self, **kwargs: object) -> SimpleNamespace:
        self.kwargs = kwargs
        return SimpleNamespace(
            choices=[SimpleNamespace(message=SimpleNamespace(content="привет"))],
            usage=SimpleNamespace(prompt_tokens=10, completion_tokens=5),
        )


def _fake_client() -> tuple[SimpleNamespace, _FakeCompletions]:
    completions = _FakeCompletions()

    async def close() -> None:
        return None

    fake = SimpleNamespace(
        chat=SimpleNamespace(completions=completions),
        close=close,
    )
    return fake, completions


async def test_disable_thinking_sends_chat_template_kwargs() -> None:
    client = LLMClient(LLMConfig(disable_thinking=True), "test-key")
    fake, completions = _fake_client()
    client._client = fake  # type: ignore[assignment]

    result = await client.generate([{"role": "user", "content": "hi"}])

    assert result.text == "привет"
    assert result.used_tools is False
    assert completions.kwargs["extra_body"] == {"chat_template_kwargs": {"enable_thinking": False}}


def test_builds_tool_call_roundtrip() -> None:
    import asyncio
    from types import SimpleNamespace

    from gremlin.config import LLMConfig
    from gremlin.llm import LLMClient

    calls: list[dict[str, object]] = []
    responses = [
        SimpleNamespace(
            choices=[
                SimpleNamespace(
                    message=SimpleNamespace(
                        content=None,
                        tool_calls=[
                            SimpleNamespace(
                                id="call-1",
                                function=SimpleNamespace(
                                    name="add_chat_note",
                                    arguments='{"note": "мем про лопату"}',
                                ),
                            )
                        ],
                    )
                )
            ],
            usage=SimpleNamespace(prompt_tokens=10, completion_tokens=5),
        ),
        SimpleNamespace(
            choices=[SimpleNamespace(message=SimpleNamespace(content="Запомнил, грязно пошутил."))],
            usage=SimpleNamespace(prompt_tokens=12, completion_tokens=6),
        ),
    ]

    class _Completions:
        async def create(self, **kwargs: object) -> SimpleNamespace:
            calls.append(kwargs)
            return responses.pop(0)

    async def close() -> None:
        return None

    client = LLMClient(LLMConfig(disable_thinking=True), "test-key")
    client._client = SimpleNamespace(chat=SimpleNamespace(completions=_Completions()), close=close)  # type: ignore[assignment]

    seen: list[tuple[str, str]] = []

    async def executor(name: str, arguments: str) -> str:
        seen.append((name, arguments))
        return "OK: заметка добавлена"

    tools = [{"type": "function", "function": {"name": "add_chat_note"}}]
    result = asyncio.run(
        client.generate(
            [{"role": "user", "content": "запиши мем"}], tools=tools, tool_executor=executor
        )
    )

    assert result.text == "Запомнил, грязно пошутил."
    assert result.used_tools is True
    assert result.prompt_tokens == 22
    assert result.completion_tokens == 11
    assert seen == [("add_chat_note", '{"note": "мем про лопату"}')]
    assert len(calls) == 2
    assert calls[0]["tool_choice"] == "auto"
    second_messages = calls[1]["messages"]
    assert isinstance(second_messages, list)
    assert second_messages[-1]["role"] == "tool"
    assert second_messages[-1]["content"] == "OK: заметка добавлена"


async def test_thinking_enabled_by_default_does_not_send_extra_body() -> None:
    client = LLMClient(LLMConfig(disable_thinking=False), "test-key")
    fake, completions = _fake_client()
    client._client = fake  # type: ignore[assignment]

    await client.generate([{"role": "user", "content": "hi"}])

    assert "extra_body" not in completions.kwargs
