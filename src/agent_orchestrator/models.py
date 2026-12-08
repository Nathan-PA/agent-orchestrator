"""Modelos de dados compartilhados: plano, passos, resultados e ações pendentes."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, Field, model_validator


class PlanError(ValueError):
    """Plano inválido: id duplicado, dependência inexistente, ciclo ou worker desconhecido."""


class StepStatus(StrEnum):
    OK = "ok"
    FAILED = "failed"
    DENIED = "denied"
    DRY_RUN = "dry_run"
    SKIPPED = "skipped"

    @property
    def satisfied(self) -> bool:
        """Se o passo entrega dados utilizáveis para quem depende dele."""
        return self in (StepStatus.OK, StepStatus.DRY_RUN)


class Step(BaseModel):
    id: str
    worker: str
    params: dict[str, Any] = Field(default_factory=dict)
    depends_on: list[str] = Field(default_factory=list)


class Plan(BaseModel):
    name: str
    steps: list[Step]
    inputs: dict[str, Any] = Field(default_factory=dict)

    @model_validator(mode="after")
    def _validate_graph(self) -> Plan:
        ids = [s.id for s in self.steps]
        if len(ids) != len(set(ids)):
            raise PlanError("ids de passo duplicados")
        known = set(ids)
        for step in self.steps:
            missing = set(step.depends_on) - known
            if missing:
                raise PlanError(f"passo {step.id!r} depende de ids inexistentes: {sorted(missing)}")
        self.layers()  # detecta ciclos
        return self

    @classmethod
    def sequence(
        cls,
        name: str,
        steps: list[tuple[str, dict[str, Any]]],
        inputs: dict[str, Any] | None = None,
    ) -> Plan:
        """Monta um plano linear: cada passo depende do anterior."""
        built: list[Step] = []
        for index, (worker, params) in enumerate(steps):
            deps = [built[-1].id] if built else []
            built.append(
                Step(id=f"{index + 1}-{worker}", worker=worker, params=params, depends_on=deps)
            )
        return cls(name=name, steps=built, inputs=inputs or {})

    def layers(self) -> list[list[Step]]:
        """Ordenação topológica em camadas; passos da mesma camada podem rodar em paralelo."""
        by_id = {s.id: s for s in self.steps}
        remaining = {s.id: set(s.depends_on) for s in self.steps}
        done: set[str] = set()
        layers: list[list[Step]] = []
        while remaining:
            ready = [sid for sid, deps in remaining.items() if deps <= done]
            if not ready:
                raise PlanError("o plano contém um ciclo de dependências")
            layers.append([by_id[sid] for sid in ready])
            done.update(ready)
            for sid in ready:
                del remaining[sid]
        return layers


class PendingAction(BaseModel):
    """Efeito colateral proposto por um worker, que só ocorre com aprovação."""

    step_id: str = ""
    worker: str = ""
    description: str
    payload: dict[str, Any] = Field(default_factory=dict)


class WorkerOutput(BaseModel):
    data: dict[str, Any] = Field(default_factory=dict)
    action: PendingAction | None = None


class StepResult(BaseModel):
    step_id: str
    worker: str
    status: StepStatus
    output: dict[str, Any] = Field(default_factory=dict)
    error: str | None = None
    attempts: int = 0
    duration_s: float = 0.0
    action: PendingAction | None = None


def _now() -> datetime:
    return datetime.now(UTC)


class RunResult(BaseModel):
    run_id: str = Field(default_factory=lambda: uuid.uuid4().hex[:8])
    plan_name: str
    started_at: datetime = Field(default_factory=_now)
    finished_at: datetime | None = None
    steps: list[StepResult] = Field(default_factory=list)

    @property
    def ok(self) -> bool:
        return all(s.status.satisfied for s in self.steps)

    def get(self, step_id: str) -> StepResult:
        return next(s for s in self.steps if s.step_id == step_id)
