import asyncio

from agent_orchestrator import FakeLLM, Orchestrator, Plan, Registry, RunLog, Step, StepStatus


def build(reg, **kwargs):
    sleeps: list[float] = []

    async def fake_sleep(delay):
        sleeps.append(delay)

    orch = Orchestrator(FakeLLM(), registry=reg, sleep=fake_sleep, **kwargs)
    return orch, sleeps


async def test_retry_with_exponential_backoff_then_success():
    reg = Registry()
    calls = {"n": 0}

    @reg.register(name="flaky", max_retries=3)
    async def flaky(ctx):
        calls["n"] += 1
        if calls["n"] < 3:
            raise ConnectionError("rede")
        return {"ok": True}

    log = RunLog()
    orch, sleeps = build(reg, backoff_base_s=1.0, runlog=log)
    result = await orch.run(Plan(name="r", steps=[Step(id="s", worker="flaky")]))
    step = result.get("s")
    assert step.status is StepStatus.OK and step.attempts == 3
    assert sleeps == [1.0, 2.0]
    assert [e["event"] for e in log.events].count("step_retry") == 2


async def test_retries_exhausted_fails():
    reg = Registry()

    @reg.register(name="dead", max_retries=1)
    async def dead(ctx):
        raise ValueError("sempre")

    orch, sleeps = build(reg)
    step = (await orch.run(Plan(name="r", steps=[Step(id="s", worker="dead")]))).get("s")
    assert step.status is StepStatus.FAILED and step.attempts == 2
    assert step.error == "ValueError: sempre" and len(sleeps) == 1


async def test_timeout_fails_step():
    reg = Registry()

    @reg.register(name="slow", timeout_s=0.01)
    async def slow(ctx):
        await asyncio.sleep(1)
        return {}

    orch, _ = build(reg)
    step = (await orch.run(Plan(name="r", steps=[Step(id="s", worker="slow")]))).get("s")
    assert step.status is StepStatus.FAILED
    assert step.error.startswith("TimeoutError")


async def test_timeout_then_retry_recovers():
    reg = Registry()
    calls = {"n": 0}

    @reg.register(name="w", timeout_s=0.02, max_retries=1)
    async def w(ctx):
        calls["n"] += 1
        if calls["n"] == 1:
            await asyncio.sleep(1)
        return {"n": calls["n"]}

    orch, _ = build(reg)
    step = (await orch.run(Plan(name="r", steps=[Step(id="s", worker="w")]))).get("s")
    assert step.status is StepStatus.OK and step.output == {"n": 2}
