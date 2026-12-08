"""Interface de linha de comando: `demo`, `run` e `workers`."""

from __future__ import annotations

import argparse
import asyncio
import importlib
import sys
from pathlib import Path

from .approval import ApprovalGate, Decision, PromptGate, StaticGate
from .cache import DiskCache
from .llm import CachedLLM, FakeLLM, LLMProvider, build_default_llm
from .models import Plan
from .orchestrator import Orchestrator
from .registry import default_registry
from .report import render_report
from .runlog import RunLog


def _gate(args: argparse.Namespace) -> ApprovalGate:
    if args.auto_approve:
        return StaticGate(Decision.APPROVE)
    if args.dry_run:
        return StaticGate(Decision.DRY_RUN)
    return PromptGate()


def _add_common(parser: argparse.ArgumentParser) -> None:
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--auto-approve", action="store_true", help="aprova todas as ações")
    mode.add_argument("--dry-run", action="store_true", help="mostra as ações sem executá-las")
    parser.add_argument(
        "--out", default="demo-output", help="pasta de saída (log, relatório, cache)"
    )


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="agent-orchestrator", description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    _add_common(sub.add_parser("demo", help="roda o plano de exemplo offline"))
    run = sub.add_parser("run", help="roda um plano em JSON")
    run.add_argument("plan", help="caminho do arquivo JSON do plano")
    run.add_argument(
        "--import",
        dest="modules",
        action="append",
        default=[],
        help="módulo com workers a importar (repetível)",
    )
    _add_common(run)
    sub.add_parser("workers", help="lista os workers por pilar")
    return parser


def _execute(plan: Plan, llm: LLMProvider, args: argparse.Namespace) -> int:
    out = Path(args.out)
    runlog = RunLog(out / "runlog.jsonl")
    orchestrator = Orchestrator(llm, gate=_gate(args), runlog=runlog)
    result = asyncio.run(orchestrator.run(plan))
    extra = (
        {"Cache": f"{llm.hits} acertos, {llm.misses} falhas"} if isinstance(llm, CachedLLM) else {}
    )
    report_path = out / "report.md"
    report_path.write_text(render_report(result, extra), encoding="utf-8")
    for step in result.steps:
        print(f"{step.step_id:<12} {step.status.value:<8} tentativas={step.attempts}")
    print(f"\nLog: {out / 'runlog.jsonl'}\nRelatório: {report_path}")
    return 0 if result.ok else 1


def main(argv: list[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    from . import demo  # registra os workers de exemplo

    if args.command == "workers":
        for pillar, workers in default_registry.pillars().items():
            print(f"[{pillar}]")
            for w in workers:
                flag = " (aprovação)" if w.requires_approval else ""
                print(f"  {w.name}{flag}: {w.description}")
        return 0
    if args.command == "demo":
        from .demo.fake import demo_responder

        llm = CachedLLM(FakeLLM(demo_responder), DiskCache(Path(args.out) / "cache"))
        return _execute(demo.demo_plan(), llm, args)
    for module in args.modules:
        importlib.import_module(module)
    plan = Plan.model_validate_json(Path(args.plan).read_text(encoding="utf-8"))
    return _execute(plan, build_default_llm(str(Path(args.out) / "cache")), args)


if __name__ == "__main__":
    sys.exit(main())
