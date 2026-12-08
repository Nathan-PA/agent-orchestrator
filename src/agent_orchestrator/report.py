"""Relatório final em Markdown."""

from __future__ import annotations

import json

from .models import RunResult

ICONS = {
    "ok": "OK",
    "failed": "FALHOU",
    "denied": "NEGADO",
    "dry_run": "SIMULADO",
    "skipped": "PULADO",
}


def _cell(value: str) -> str:
    return value.replace("|", "\\|").replace("\n", " ")


def render_report(result: RunResult, extra: dict[str, str] | None = None) -> str:
    duration = (
        (result.finished_at - result.started_at).total_seconds() if result.finished_at else 0.0
    )
    lines = [
        f"# Relatório da execução `{result.run_id}`",
        "",
        f"- Plano: **{result.plan_name}**",
        f"- Resultado geral: **{'sucesso' if result.ok else 'com pendências ou falhas'}**",
        f"- Duração: {duration:.2f}s",
    ]
    lines += [f"- {key}: {value}" for key, value in (extra or {}).items()]
    lines += [
        "",
        "## Passos",
        "",
        "| Passo | Worker | Status | Tentativas | Tempo |",
        "|---|---|---|---|---|",
    ]
    for step in result.steps:
        status = ICONS[step.status.value]
        lines.append(
            f"| {_cell(step.step_id)} | {step.worker} | {status} "
            f"| {step.attempts} | {step.duration_s:.2f}s |"
        )
    for step in result.steps:
        lines += ["", f"### {step.step_id} ({ICONS[step.status.value]})", ""]
        if step.error:
            lines.append(f"Erro: `{_cell(step.error)}`")
            lines.append("")
        if step.action:
            lines.append(f"Ação proposta: {step.action.description}")
            lines.append("")
        if step.output:
            lines += ["```json", json.dumps(step.output, ensure_ascii=False, indent=2), "```"]
    return "\n".join(lines) + "\n"
