import pytest

from agent_orchestrator import (
    AnthropicProvider,
    CachedLLM,
    DiskCache,
    FakeLLM,
    FallbackLLM,
    LLMError,
    LLMRequest,
)
from agent_orchestrator.llm import DEFAULT_MODEL, build_default_llm

REQ = LLMRequest(prompt="olá")


async def test_fake_llm_records_calls_and_fails_on_demand():
    fake = FakeLLM(lambda r: r.prompt.upper(), fail_times=1)
    with pytest.raises(LLMError):
        await fake.complete(REQ)
    assert (await fake.complete(REQ)).text == "OLÁ"
    assert len(fake.calls) == 2
    assert (await FakeLLM().complete(REQ)).text.startswith("[fake]")


async def test_fallback_uses_next_provider():
    broken = FakeLLM(fail_times=99)
    good = FakeLLM(lambda r: "bom")
    resp = await FallbackLLM([broken, good]).complete(REQ)
    assert resp.text == "bom" and len(broken.calls) == 1


async def test_fallback_stops_at_first_success():
    first, second = FakeLLM(lambda r: "um"), FakeLLM(lambda r: "dois")
    assert (await FallbackLLM([first, second]).complete(REQ)).text == "um"
    assert second.calls == []


async def test_fallback_all_fail_and_empty_chain():
    chain = FallbackLLM([FakeLLM(fail_times=9), FakeLLM(fail_times=9)])
    with pytest.raises(LLMError, match="todos os provedores falharam"):
        await chain.complete(REQ)
    with pytest.raises(ValueError):
        FallbackLLM([])


async def test_cache_miss_then_hit(tmp_path):
    fake = FakeLLM(lambda r: "resposta")
    cached = CachedLLM(fake, DiskCache(tmp_path))
    first = await cached.complete(REQ)
    second = await cached.complete(REQ)
    assert (first.cached, second.cached) == (False, True)
    assert second.text == "resposta" and len(fake.calls) == 1
    assert (cached.hits, cached.misses) == (1, 1)
    await cached.complete(LLMRequest(prompt="outro"))
    assert cached.misses == 2


async def test_cache_persists_across_instances_and_namespaces(tmp_path):
    cache = DiskCache(tmp_path)
    await CachedLLM(FakeLLM(lambda r: "x"), cache, namespace="v1").complete(REQ)
    fake = FakeLLM(lambda r: "y")
    assert (await CachedLLM(fake, cache, namespace="v1").complete(REQ)).cached
    assert not (await CachedLLM(fake, cache, namespace="v2").complete(REQ)).cached


async def test_corrupted_cache_entry_is_a_miss(tmp_path):
    cache = DiskCache(tmp_path)
    cached = CachedLLM(FakeLLM(lambda r: "novo"), cache)
    await cached.complete(REQ)
    for path in tmp_path.rglob("*.json"):
        path.write_text("{lixo", encoding="utf-8")
    assert (await cached.complete(REQ)).text == "novo"
    assert cached.misses == 2


class _Block:
    type = "text"

    def __init__(self, text):
        self.text = text


class _Messages:
    def __init__(self, error=None):
        self.error, self.kwargs = error, None

    async def create(self, **kwargs):
        self.kwargs = kwargs
        if self.error:
            raise self.error
        return type("M", (), {"content": [_Block("a"), _Block("b")]})()


class _Client:
    def __init__(self, error=None):
        self.messages = _Messages(error)


async def test_anthropic_provider_with_injected_client(monkeypatch):
    monkeypatch.delenv("ANTHROPIC_MODEL", raising=False)
    client = _Client()
    provider = AnthropicProvider(api_key="k", client=client)
    resp = await provider.complete(LLMRequest(prompt="p", system="s", max_tokens=9))
    assert resp.text == "ab" and resp.model == DEFAULT_MODEL == "claude-haiku-5-5"
    assert client.messages.kwargs["system"] == "s" and client.messages.kwargs["max_tokens"] == 9
    await provider.complete(REQ)
    assert "system" not in client.messages.kwargs


async def test_anthropic_model_from_env_and_error_wrapping(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_MODEL", "modelo-x")
    provider = AnthropicProvider(client=_Client(error=RuntimeError("429")))
    assert provider.model == "modelo-x"
    with pytest.raises(LLMError, match="429"):
        await provider.complete(REQ)


def test_from_env_and_default_builder(monkeypatch, tmp_path):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    assert AnthropicProvider.from_env() is None
    llm = build_default_llm(str(tmp_path))
    assert isinstance(llm, CachedLLM) and [p.name for p in llm.inner.providers] == ["fake"]
    monkeypatch.setenv("ANTHROPIC_API_KEY", "k")
    assert isinstance(AnthropicProvider.from_env(), AnthropicProvider)
    assert [p.name for p in build_default_llm().providers] == ["anthropic", "fake"]


async def test_anthropic_missing_sdk_and_passthrough_errors(monkeypatch):
    import sys

    monkeypatch.setitem(sys.modules, "anthropic", None)
    with pytest.raises(LLMError, match="instale o extra"):
        await AnthropicProvider(api_key="k").complete(REQ)
    with pytest.raises(LLMError, match="direto"):
        await AnthropicProvider(client=_Client(error=LLMError("direto"))).complete(REQ)
