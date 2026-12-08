"""Registro de workers com registro por decorator e agrupamento em pilares."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Callable
from typing import overload

from .worker import FunctionWorker, Worker, WorkerFn


class RegistryError(KeyError):
    pass


class Registry:
    def __init__(self) -> None:
        self._workers: dict[str, Worker] = {}

    def add(self, worker: Worker) -> Worker:
        if worker.name in self._workers:
            raise RegistryError(f"worker já registrado: {worker.name!r}")
        self._workers[worker.name] = worker
        return worker

    @overload
    def register(self, target: type[Worker]) -> type[Worker]: ...
    @overload
    def register(
        self,
        target: None = None,
        *,
        name: str,
        pillar: str = "general",
        description: str = "",
        requires_approval: bool = False,
        timeout_s: float | None = 30.0,
        max_retries: int = 0,
    ) -> Callable[[WorkerFn], WorkerFn]: ...

    def register(self, target=None, **options):
        """Decorator. Em classe `Worker`, usa os atributos; em função, exige `name=`."""
        if target is not None:
            self.add(target())
            return target

        def decorator(fn: WorkerFn) -> WorkerFn:
            self.add(FunctionWorker(fn, **options))
            return fn

        return decorator

    def get(self, name: str) -> Worker:
        try:
            return self._workers[name]
        except KeyError:
            raise RegistryError(f"worker desconhecido: {name!r}") from None

    def __contains__(self, name: object) -> bool:
        return name in self._workers

    def __len__(self) -> int:
        return len(self._workers)

    def pillars(self) -> dict[str, list[Worker]]:
        """Workers agrupados por pilar, ordenados por nome."""
        grouped: dict[str, list[Worker]] = defaultdict(list)
        for worker in sorted(self._workers.values(), key=lambda w: w.name):
            grouped[worker.pillar].append(worker)
        return dict(sorted(grouped.items()))


default_registry = Registry()
register = default_registry.register
