"""Orquestrador: executa um plano em camadas, com paralelismo limitado, retry e timeout."""

from __future__ import annotations

import asyncio
import time
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from typing import Any

from .approval import ApprovalGate, Decision, StaticGate
from .llm import LLMProvider
from .models import (
    PendingAction,
    Plan,
    PlanError,
    RunResult,
    Step,
    StepResult,
    StepStatus,
    WorkerOutput,
)
from .registry import Registry, default_registry
from .runlog import RunLog
from .worker import StepContext, Worker

Sleep = Callable[[float], Awaitable[None]]


class Orchestrator:
    def __init__(
        self,
        llm: LLMProvider,
        *,
        registry: Registry | None = None,
        gate: ApprovalGate | None = None,
        runlog: RunLog | None = None,
        max_parallel: int = 4,
        backoff_base_s: float = 0.5,
        sleep: Sleep = asyncio.sleep,
    ) -> None:
        if max_parallel < 1:
            raise ValueError("max_parallel deve ser >= 1")
        self.llm = llm
        self.registry = registry or default_registry
        self.gate = gate or StaticGate(Decision.DENY)  # seguro por padrão
        self.log = runlog or RunLog()
        self.max_parallel = max_parallel
        self.backoff_base_s = backoff_base_s
        self._sleep = sleep

    async def run(self, plan: Plan) -> RunResult:
        unknown = sorted({s.worker for s in plan.steps if s.worker not in self.registry})
        if unknown:
            raise PlanError(f"workers não registrados: {unknown}")

        result = RunResult(plan_name=plan.name)
        done: dict[str, StepResult] = {}
        semaphore = asyncio.Semaphore(self.max_parallel)
        approval_lock = asyncio.Lock()  # uma pergunta por vez no terminal
        self.log.emit("run_started", run_id=result.run_id, plan=plan.name)

        for layer in plan.layers():
            batch = await asyncio.gather(
                *(self._guarded(s, plan, done, semaphore, approval_lock) for s in layer)
            )
            done.update({r.step_id: r for r in batch})

        result.steps = [done[s.id] for s in plan.steps]
        result.finished_at = datetime.now(UTC)
        self.log.emit("run_finished", run_id=result.run_id, ok=result.ok)
        return result

    async def _guarded(
        self,
        step: Step,
        plan: Plan,
        done: dict[str, StepResult],
        semaphore: asyncio.Semaphore,
        approval_lock: asyncio.Lock,
    ) -> StepResult:
        blocked = [d for d in step.depends_on if not done[d].status.satisfied]
        if blocked:
            self.log.emit("step_skipped", step=step.id, blocked_by=blocked)
            return StepResult(
                step_id=step.id,
                worker=step.worker,
                status=StepStatus.SKIPPED,
                error=f"dependências não satisfeitas: {blocked}",
            )
        upstream = {d: done[d].output for d in step.depends_on}
        async with semaphore:
            return await self._execute(step, plan, upstream, approval_lock)

    async def _execute(
        self, step: Step, plan: Plan, upstream: dict[str, Any], approval_lock: asyncio.Lock
    ) -> StepResult:
        worker = self.registry.get(step.worker)
        ctx = StepContext(step.id, step.params, plan.inputs, upstream, self.llm)
        started = time.perf_counter()
        output, attempts, error = await self._run_with_retry(worker, step, ctx)
        result = StepResult(
            step_id=step.id, worker=step.worker, status=StepStatus.OK, attempts=attempts
        )
        if output is None:
            result.status, result.error = StepStatus.FAILED, error
        elif worker.requires_approval:
            await self._apply_gate(worker, step, output, result, approval_lock)
        else:
            result.output = output.data
        result.duration_s = time.perf_counter() - started
        self.log.emit(
            "step_finished",
            step=step.id,
            status=result.status.value,
            attempts=attempts,
            duration_s=round(result.duration_s, 4),
            error=result.error,
        )
        return result

    async def _run_with_retry(
        self, worker: Worker, step: Step, ctx: StepContext
    ) -> tuple[WorkerOutput | None, int, str | None]:
        total = worker.max_retries + 1
        error = None
        for attempt in range(1, total + 1):
            self.log.emit("step_started", step=step.id, worker=worker.name, attempt=attempt)
            try:
                raw = await asyncio.wait_for(worker.run(ctx), timeout=worker.timeout_s)
                output = raw if isinstance(raw, WorkerOutput) else WorkerOutput(data=dict(raw))
                return output, attempt, None
            except Exception as exc:  # noqa: BLE001 - qualquer falha de worker vira retry/falha
                error = f"{type(exc).__name__}: {exc}" if str(exc) else type(exc).__name__
                if attempt < total:
                    delay = self.backoff_base_s * 2 ** (attempt - 1)
                    self.log.emit(
                        "step_retry", step=step.id, attempt=attempt, delay_s=delay, error=error
                    )
                    await self._sleep(delay)
        return None, total, error

    async def _apply_gate(
        self,
        worker: Worker,
        step: Step,
        output: WorkerOutput,
        result: StepResult,
        approval_lock: asyncio.Lock,
    ) -> None:
        action = output.action or PendingAction(
            description=f"Executar a ação de {worker.name}", payload=output.data
        )
        action = action.model_copy(update={"step_id": step.id, "worker": worker.name})
        result.action = action
        result.output = output.data
        async with approval_lock:
            decision = await self.gate.decide(action)
        self.log.emit("approval", step=step.id, decision=decision.value)
        if decision is Decision.APPROVE:
            try:
                execution = await worker.execute(action)
            except Exception as exc:  # noqa: BLE001
                result.status, result.error = StepStatus.FAILED, f"{type(exc).__name__}: {exc}"
                return
            result.output = {**output.data, "execution": execution}
        elif decision is Decision.DRY_RUN:
            result.status = StepStatus.DRY_RUN
        else:
            result.status = StepStatus.DENIED
