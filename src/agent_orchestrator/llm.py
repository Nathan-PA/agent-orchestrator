"""Abstração de LLM: provedores, cadeia de fallback e cache por hash de conteúdo."""

from __future__ import annotations

import os
from collections.abc import Callable, Sequence
from typing import Any, Protocol, runtime_checkable

from pydantic import BaseModel

from .cache import DiskCache, content_hash

DEFAULT_MODEL = "claude-haiku-5-5"


class LLMError(RuntimeError):
    """Falha de um provedor ou de toda a cadeia."""


class LLMRequest(BaseModel):
    prompt: str
    system: str = ""
    max_tokens: int = 512


class LLMResponse(BaseModel):
    text: str
    provider: str
    model: str = ""
    cached: bool = False


@runtime_checkable
class LLMProvider(Protocol):
    name: str

    async def complete(self, request: LLMRequest) -> LLMResponse: ...


class FakeLLM:
    """Provedor determinístico e offline, usado em testes e na demonstração."""

    name = "fake"

    def __init__(
        self,
        responder: Callable[[LLMRequest], str] | None = None,
        *,
        fail_times: int = 0,
    ) -> None:
        self._responder = responder or (lambda req: f"[fake] {req.prompt[:60]}")
        self._remaining_failures = fail_times
        self.calls: list[LLMRequest] = []

    async def complete(self, request: LLMRequest) -> LLMResponse:
        self.calls.append(request)
        if self._remaining_failures > 0:
            self._remaining_failures -= 1
            raise LLMError("falha simulada do FakeLLM")
        return LLMResponse(text=self._responder(request), provider=self.name, model="fake-1")


class AnthropicProvider:
    """Provedor real via SDK `anthropic`. O modelo vem de ANTHROPIC_MODEL."""

    name = "anthropic"

    def __init__(
        self, api_key: str | None = None, model: str | None = None, client: Any | None = None
    ) -> None:
        self.model = model or os.environ.get("ANTHROPIC_MODEL", DEFAULT_MODEL)
        self._api_key = api_key or os.environ.get("ANTHROPIC_API_KEY")
        self._client = client

    @classmethod
    def from_env(cls) -> AnthropicProvider | None:
        """Retorna o provedor apenas se ANTHROPIC_API_KEY estiver definida."""
        return cls() if os.environ.get("ANTHROPIC_API_KEY") else None

    def _get_client(self) -> Any:
        if self._client is None:
            try:
                from anthropic import AsyncAnthropic
            except ImportError as exc:
                raise LLMError(
                    "instale o extra: pip install 'agent-orchestrator[anthropic]'"
                ) from exc
            self._client = AsyncAnthropic(api_key=self._api_key)
        return self._client

    async def complete(self, request: LLMRequest) -> LLMResponse:
        kwargs: dict[str, Any] = {
            "model": self.model,
            "max_tokens": request.max_tokens,
            "messages": [{"role": "user", "content": request.prompt}],
        }
        if request.system:
            kwargs["system"] = request.system
        try:
            message = await self._get_client().messages.create(**kwargs)
        except LLMError:
            raise
        except Exception as exc:
            raise LLMError(f"anthropic: {exc}") from exc
        text = "".join(b.text for b in message.content if getattr(b, "type", "") == "text")
        return LLMResponse(text=text, provider=self.name, model=self.model)


class FallbackLLM:
    """Tenta cada provedor em ordem e devolve a primeira resposta bem-sucedida."""

    name = "fallback"

    def __init__(self, providers: Sequence[LLMProvider]) -> None:
        if not providers:
            raise ValueError("a cadeia precisa de ao menos um provedor")
        self.providers = list(providers)

    async def complete(self, request: LLMRequest) -> LLMResponse:
        errors: list[str] = []
        for provider in self.providers:
            try:
                return await provider.complete(request)
            except Exception as exc:
                errors.append(f"{provider.name}: {exc}")
        raise LLMError("todos os provedores falharam: " + "; ".join(errors))


class CachedLLM:
    """Memoiza respostas em disco, usando o hash do pedido como chave."""

    name = "cached"

    def __init__(self, inner: LLMProvider, cache: DiskCache, namespace: str = "") -> None:
        self.inner = inner
        self.cache = cache
        self.namespace = namespace
        self.hits = 0
        self.misses = 0

    async def complete(self, request: LLMRequest) -> LLMResponse:
        key = content_hash(request.model_dump(), self.namespace)
        stored = self.cache.get(key)
        if stored is not None:
            self.hits += 1
            return LLMResponse(**{**stored, "cached": True})
        self.misses += 1
        response = await self.inner.complete(request)
        self.cache.put(key, response.model_dump(exclude={"cached"}))
        return response


def build_default_llm(cache_dir: str | None = None) -> LLMProvider:
    """Anthropic (se houver chave) com FakeLLM como último recurso, com cache opcional."""
    chain: list[LLMProvider] = []
    real = AnthropicProvider.from_env()
    if real is not None:
        chain.append(real)
    chain.append(FakeLLM())
    llm: LLMProvider = FallbackLLM(chain)
    return CachedLLM(llm, DiskCache(cache_dir)) if cache_dir else llm
