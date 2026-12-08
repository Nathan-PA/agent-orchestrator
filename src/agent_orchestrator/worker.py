"""Contrato de worker: uma unidade de trabalho assíncrona e isolada."""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass
from typing import Any, ClassVar

from .llm import LLMProvider
from .models import PendingAction, WorkerOutput


@dataclass(frozen=True)
class StepContext:
    """O que um worker recebe: parâmetros do passo, entradas do plano e saídas já prontas."""

    step_id: str
    params: Mapping[str, Any]
    inputs: Mapping[str, Any]
    upstream: Mapping[str, Mapping[str, Any]]
    llm: LLMProvider

    def require(self, key: str) -> Any:
        """Lê `params[key]` ou, se ausente, `inputs[key]`."""
        if key in self.params:
            return self.params[key]
        if key in self.inputs:
            return self.inputs[key]
        raise KeyError(f"parâmetro obrigatório ausente: {key!r}")

    def upstream_value(self, key: str, default: Any = None) -> Any:
        """Primeiro valor de `key` encontrado nas saídas dos passos anteriores."""
        for output in self.upstream.values():
            if key in output:
                return output[key]
        return default


class Worker(ABC):
    """Base de worker. Subclasses definem metadados de classe e implementam `run`."""

    name: ClassVar[str]
    pillar: ClassVar[str] = "general"
    description: ClassVar[str] = ""
    requires_approval: ClassVar[bool] = False
    timeout_s: ClassVar[float | None] = 30.0
    max_retries: ClassVar[int] = 0

    @abstractmethod
    async def run(self, ctx: StepContext) -> WorkerOutput | dict[str, Any]:
        """Executa o trabalho. Com `requires_approval`, deve apenas preparar o efeito."""

    async def execute(self, action: PendingAction) -> dict[str, Any]:
        """Aplica a ação aprovada. O padrão não faz nada além de registrar a execução."""
        return {"executed": True, "action": action.description}


WorkerFn = Callable[[StepContext], Awaitable[WorkerOutput | dict[str, Any]]]


class FunctionWorker(Worker):
    """Adapta uma função assíncrona para o contrato `Worker`."""

    def __init__(
        self,
        fn: WorkerFn,
        *,
        name: str,
        pillar: str = "general",
        description: str = "",
        requires_approval: bool = False,
        timeout_s: float | None = 30.0,
        max_retries: int = 0,
    ) -> None:
        self._fn = fn
        self.name = name  # type: ignore[misc]
        self.pillar = pillar  # type: ignore[misc]
        self.description = description or (fn.__doc__ or "").strip().split("\n")[0]  # type: ignore[misc]
        self.requires_approval = requires_approval  # type: ignore[misc]
        self.timeout_s = timeout_s  # type: ignore[misc]
        self.max_retries = max_retries  # type: ignore[misc]

    async def run(self, ctx: StepContext) -> WorkerOutput | dict[str, Any]:
        return await self._fn(ctx)
