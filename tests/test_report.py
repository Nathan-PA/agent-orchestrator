import json

from agent_orchestrator import (
    Decision,
    FakeLLM,
    Orchestrator,
    Plan,
    Registry,
    RunLog,
    StaticGate,
    Step,
    Worker,
    WorkerOutput,
    render_report,
)


async def test_report_and_jsonl_log(tmp_path):
    reg = Registry()

    @reg.register(name="good")
    async def good(ctx):
        return {"msg": "a|b"}

    @reg.register(name="bad")
    async def bad(ctx):
        raise RuntimeError("falhou\ncom quebra")

    @reg.register
    class Ask(Worker):
        name = "ask"
        requires_approval = True

        async def run(self, ctx):
            return WorkerOutput(data={"x": 1})

    plan = Plan(
        name="meu-plano",
        steps=[
            Step(id="g", worker="good"),
            Step(id="b", worker="bad"),
            Step(id="s", worker="ask", depends_on=["g"]),
            Step(id="k", worker="good", depends_on=["b"]),
        ],
    )
    log_path = tmp_path / "logs" / "run.jsonl"
    orch = Orchestrator(
        FakeLLM(), registry=reg, gate=StaticGate(Decision.DRY_RUN), runlog=RunLog(log_path)
    )
    result = await orch.run(plan)

    report = render_report(result, {"Cache": "1 acerto"})
    assert f"# Relatório da execução `{result.run_id}`" in report
    assert "**meu-plano**" in report and "com pendências ou falhas" in report
    assert "- Cache: 1 acerto" in report
    for label in ("OK", "FALHOU", "SIMULADO", "PULADO"):
        assert label in report
    assert "Ação proposta: Executar a ação de ask" in report
    assert "falhou com quebra" in report and "a\\|b" not in report.split("```json")[0]

    lines = [json.loads(line) for line in log_path.read_text(encoding="utf-8").splitlines()]
    events = [line["event"] for line in lines]
    assert events[0] == "run_started" and events[-1] == "run_finished"
    assert {"step_started", "step_finished", "step_skipped", "approval"} <= set(events)
    assert all("ts" in line for line in lines)


async def test_report_success_header():
    reg = Registry()

    @reg.register(name="ok")
    async def ok(ctx):
        return {}

    result = await Orchestrator(FakeLLM(), registry=reg).run(
        Plan(name="p", steps=[Step(id="a", worker="ok")])
    )
    assert "**sucesso**" in render_report(result)
