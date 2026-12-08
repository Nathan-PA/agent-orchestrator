import pytest

from agent_orchestrator import (
    Decision,
    FakeLLM,
    Orchestrator,
    PendingAction,
    Plan,
    PromptGate,
    Registry,
    StaticGate,
    Step,
    StepStatus,
    Worker,
    WorkerOutput,
)

EXECUTED: list[str] = []


def make_registry() -> Registry:
    reg = Registry()

    @reg.register
    class Send(Worker):
        name = "send"
        requires_approval = True

        async def run(self, ctx):
            return WorkerOutput(
                data={"draft": "oi"},
                action=PendingAction(description="enviar", payload={"to": "x"}),
            )

        async def execute(self, action):
            EXECUTED.append(action.description)
            return {"sent": True}

    @reg.register(name="after")
    async def after(ctx):
        return {"saw": ctx.upstream["s"]["draft"]}

    return reg


PLAN = Plan(
    name="p",
    steps=[Step(id="s", worker="send"), Step(id="a", worker="after", depends_on=["s"])],
)


@pytest.fixture(autouse=True)
def _reset():
    EXECUTED.clear()


async def test_approved_executes_side_effect():
    orch = Orchestrator(FakeLLM(), registry=make_registry(), gate=StaticGate(Decision.APPROVE))
    result = await orch.run(PLAN)
    assert EXECUTED == ["enviar"]
    step = result.get("s")
    assert step.status is StepStatus.OK
    assert step.output == {"draft": "oi", "execution": {"sent": True}}
    assert step.action.step_id == "s" and step.action.worker == "send"
    assert result.get("a").status is StepStatus.OK


async def test_denied_skips_effect_and_dependents():
    orch = Orchestrator(FakeLLM(), registry=make_registry(), gate=StaticGate(Decision.DENY))
    result = await orch.run(PLAN)
    assert EXECUTED == []
    assert result.get("s").status is StepStatus.DENIED
    assert result.get("a").status is StepStatus.SKIPPED
    assert not result.ok


async def test_default_gate_denies():
    result = await Orchestrator(FakeLLM(), registry=make_registry()).run(PLAN)
    assert result.get("s").status is StepStatus.DENIED


async def test_dry_run_has_no_effect_but_feeds_dependents():
    orch = Orchestrator(FakeLLM(), registry=make_registry(), gate=StaticGate(Decision.DRY_RUN))
    result = await orch.run(PLAN)
    assert EXECUTED == []
    assert result.get("s").status is StepStatus.DRY_RUN
    assert result.get("a").output == {"saw": "oi"}
    assert result.ok


async def test_execute_failure_marks_step_failed():
    reg = Registry()

    @reg.register
    class Bad(Worker):
        name = "bad"
        requires_approval = True

        async def run(self, ctx):
            return {"k": 1}  # sem ação explícita: o orquestrador cria uma padrão

        async def execute(self, action):
            raise OSError("sem rede")

    plan = Plan(name="p", steps=[Step(id="b", worker="bad")])
    result = await Orchestrator(FakeLLM(), registry=reg, gate=StaticGate(Decision.APPROVE)).run(
        plan
    )
    assert result.get("b").status is StepStatus.FAILED
    assert "sem rede" in result.get("b").error
    assert result.get("b").action.payload == {"k": 1}


@pytest.mark.parametrize(
    ("answer", "expected"),
    [
        ("y", Decision.APPROVE),
        ("S", Decision.APPROVE),
        (" sim ", Decision.APPROVE),
        ("n", Decision.DENY),
        ("", Decision.DENY),
        ("talvez", Decision.DENY),
    ],
)
async def test_prompt_gate_answers(answer, expected):
    shown: list[str] = []
    gate = PromptGate(ask=lambda _: answer, say=shown.append)
    decision = await gate.decide(
        PendingAction(step_id="s", worker="w", description="d", payload={"a": 1})
    )
    assert decision is expected
    assert any("a: 1" in line for line in shown)


async def test_prompt_gate_eof_denies():
    def eof(_):
        raise EOFError

    assert (
        await PromptGate(ask=eof, say=lambda _: None).decide(PendingAction(description="d"))
        is Decision.DENY
    )
