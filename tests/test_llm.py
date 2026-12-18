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
    assert completions.kwargs["extra_body"] == {"chat_template_kwargs": {"enable_thinking": False}}


async def test_thinking_enabled_by_default_does_not_send_extra_body() -> None:
    client = LLMClient(LLMConfig(disable_thinking=False), "test-key")
    fake, completions = _fake_client()
    client._client = fake  # type: ignore[assignment]

    await client.generate([{"role": "user", "content": "hi"}])

    assert "extra_body" not in completions.kwargs
