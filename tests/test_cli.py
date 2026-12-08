import json

from agent_orchestrator.cli import main


def test_demo_auto_approve_and_cache(tmp_path, capsys):
    out = str(tmp_path / "o")
    assert main(["demo", "--auto-approve", "--out", out]) == 0
    first = capsys.readouterr().out
    assert "summary" in first and "email" in first
    report = (tmp_path / "o" / "report.md").read_text(encoding="utf-8")
    assert "simulated_delivery" in report and "0 acertos, 3 falhas" in report
    assert (tmp_path / "o" / "runlog.jsonl").is_file()

    assert main(["demo", "--auto-approve", "--out", out]) == 0
    assert "3 acertos, 0 falhas" in (tmp_path / "o" / "report.md").read_text(encoding="utf-8")


def test_demo_dry_run(tmp_path):
    assert main(["demo", "--dry-run", "--out", str(tmp_path)]) == 0
    report = (tmp_path / "report.md").read_text(encoding="utf-8")
    assert "SIMULADO" in report and "simulated_delivery" not in report


def test_demo_prompt_deny_and_approve(tmp_path, monkeypatch):
    monkeypatch.setattr("builtins.input", lambda _="": "n")
    assert main(["demo", "--out", str(tmp_path / "n")]) == 1
    assert "NEGADO" in (tmp_path / "n" / "report.md").read_text(encoding="utf-8")
    monkeypatch.setattr("builtins.input", lambda _="": "y")
    assert main(["demo", "--out", str(tmp_path / "y")]) == 0


def test_workers_listing(capsys):
    assert main(["workers"]) == 0
    out = capsys.readouterr().out
    assert "[demo]" in out and "draft_email (aprovação)" in out


def test_run_plan_from_json(tmp_path, capsys, monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    plan = {
        "name": "json",
        "inputs": {"text": "Uma frase. Outra frase. Terceira frase."},
        "steps": [{"id": "s", "worker": "summarize_text"}],
    }
    path = tmp_path / "plan.json"
    path.write_text(json.dumps(plan), encoding="utf-8")
    assert (
        main(
            ["run", str(path), "--out", str(tmp_path / "o"), "--import", "agent_orchestrator.demo"]
        )
        == 0
    )
    assert "ok" in capsys.readouterr().out


def test_python_dash_m_entrypoint(tmp_path, monkeypatch):
    import runpy
    import sys

    import pytest

    monkeypatch.setattr(sys, "argv", ["agent_orchestrator", "workers"])
    with pytest.raises(SystemExit) as exc:
        runpy.run_module("agent_orchestrator", run_name="__main__")
    assert exc.value.code == 0
