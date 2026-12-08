import pytest

from agent_orchestrator import FunctionWorker, Registry, Worker, WorkerOutput
from agent_orchestrator.registry import RegistryError


async def test_function_decorator_registers_with_pillar():
    reg = Registry()

    @reg.register(name="a", pillar="p1", requires_approval=True, max_retries=2)
    async def a(ctx):
        """Primeira linha da doc."""
        return {}

    worker = reg.get("a")
    assert isinstance(worker, FunctionWorker)
    assert (worker.pillar, worker.requires_approval, worker.max_retries) == ("p1", True, 2)
    assert worker.description == "Primeira linha da doc."
    assert "a" in reg and len(reg) == 1


async def test_class_decorator_and_pillar_grouping():
    reg = Registry()

    @reg.register
    class B(Worker):
        name = "b"
        pillar = "p2"

        async def run(self, ctx):
            return WorkerOutput()

    @reg.register(name="c", pillar="p1")
    async def c(ctx):
        return {}

    @reg.register(name="a", pillar="p1")
    async def a(ctx):
        return {}

    grouped = reg.pillars()
    assert list(grouped) == ["p1", "p2"]
    assert [w.name for w in grouped["p1"]] == ["a", "c"]


def test_duplicate_and_unknown():
    reg = Registry()

    @reg.register(name="x")
    async def x(ctx):
        return {}

    with pytest.raises(RegistryError):
        reg.register(name="x")(x)
    with pytest.raises(RegistryError):
        reg.get("nope")


async def test_default_execute_and_context_helpers():
    from agent_orchestrator import FakeLLM, PendingAction, StepContext

    class W(Worker):
        name = "w"

        async def run(self, ctx):
            return {}

    out = await W().execute(PendingAction(description="d"))
    assert out == {"executed": True, "action": "d"}

    ctx = StepContext("s", {"a": 1}, {"b": 2}, {"up": {"k": "v"}}, FakeLLM())
    assert ctx.require("a") == 1 and ctx.require("b") == 2
    assert ctx.upstream_value("k") == "v" and ctx.upstream_value("zz", 9) == 9
    with pytest.raises(KeyError):
        ctx.require("missing")
