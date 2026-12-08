import asyncio

import pytest
from pydantic import ValidationError

from agent_orchestrator import (
    FakeLLM,
    Orchestrator,
    Plan,
    PlanError,
    Registry,
    Step,
    StepStatus,
)


def make(reg_setup, **kwargs):
    reg = Registry()
    reg_setup(reg)
    return Orchestrator(FakeLLM(), registry=reg, **kwargs)


async def test_sequential_order_and_upstream_context():
    order = []

    def setup(reg):
        @reg.register(name="first")
        async def first(ctx):
            order.append("first")
            return {"value": ctx.inputs["seed"] + 1}

        @reg.register(name="second")
        async def second(ctx):
            order.append("second")
            return {"value": ctx.upstream["1-first"]["value"] * 10}

    plan = Plan.sequence("seq", [("first", {}), ("second", {})], inputs={"seed": 1})
    result = await make(setup).run(plan)
    assert order == ["first", "second"]
    assert result.get("2-second").output == {"value": 20}
    assert result.ok


async def test_parallel_is_bounded():
    state = {"now": 0, "peak": 0}

    def setup(reg):
        @reg.register(name="work")
        async def work(ctx):
            state["now"] += 1
            state["peak"] = max(state["peak"], state["now"])
            await asyncio.sleep(0.02)
            state["now"] -= 1
            return {}

    steps = [Step(id=f"s{i}", worker="work") for i in range(6)]
    plan = Plan(name="par", steps=steps)
    await make(setup, max_parallel=2).run(plan)
    assert state["peak"] == 2
    state.update(now=0, peak=0)
    await make(setup, max_parallel=6).run(plan)
    assert state["peak"] > 2


async def test_dependents_wait_for_layer():
    events = []

    def setup(reg):
        @reg.register(name="slow")
        async def slow(ctx):
            await asyncio.sleep(0.03)
            events.append("slow")
            return {}

        @reg.register(name="fast")
        async def fast(ctx):
            events.append("fast")
            return {}

        @reg.register(name="join")
        async def join(ctx):
            events.append("join")
            return {}

    plan = Plan(
        name="j",
        steps=[
            Step(id="a", worker="slow"),
            Step(id="b", worker="fast"),
            Step(id="c", worker="join", depends_on=["a", "b"]),
        ],
    )
    await make(setup).run(plan)
    assert events == ["fast", "slow", "join"]


async def test_failure_skips_dependents_but_not_siblings():
    def setup(reg):
        @reg.register(name="boom")
        async def boom(ctx):
            raise RuntimeError("quebrou")

        @reg.register(name="ok")
        async def ok(ctx):
            return {"x": 1}

    plan = Plan(
        name="f",
        steps=[
            Step(id="bad", worker="boom"),
            Step(id="after", worker="ok", depends_on=["bad"]),
            Step(id="side", worker="ok"),
        ],
    )
    result = await make(setup).run(plan)
    assert result.get("bad").status is StepStatus.FAILED
    assert "quebrou" in result.get("bad").error
    assert result.get("after").status is StepStatus.SKIPPED
    assert result.get("side").status is StepStatus.OK
    assert not result.ok


def test_plan_validation():
    with pytest.raises(ValidationError, match="duplicados"):
        Plan(name="x", steps=[Step(id="a", worker="w"), Step(id="a", worker="w")])
    with pytest.raises(ValidationError, match="inexistentes"):
        Plan(name="x", steps=[Step(id="a", worker="w", depends_on=["z"])])
    with pytest.raises(ValidationError, match="ciclo"):
        Plan(
            name="x",
            steps=[
                Step(id="a", worker="w", depends_on=["b"]),
                Step(id="b", worker="w", depends_on=["a"]),
            ],
        )


async def test_unknown_worker_and_bad_config():
    orch = Orchestrator(FakeLLM(), registry=Registry())
    with pytest.raises(PlanError, match="não registrados"):
        await orch.run(Plan(name="x", steps=[Step(id="a", worker="ghost")]))
    with pytest.raises(ValueError):
        Orchestrator(FakeLLM(), max_parallel=0)
