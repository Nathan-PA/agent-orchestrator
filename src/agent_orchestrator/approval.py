"""Portão de aprovação humana: nenhum efeito colateral acontece sem passar por aqui."""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from enum import StrEnum
from typing import Protocol

from .models import PendingAction


class Decision(StrEnum):
    APPROVE = "approve"
    DENY = "deny"
    DRY_RUN = "dry_run"


class ApprovalGate(Protocol):
    async def decide(self, action: PendingAction) -> Decision: ...


class StaticGate:
    """Responde sempre a mesma decisão (--auto-approve, --dry-run ou negar tudo)."""

    def __init__(self, decision: Decision) -> None:
        self.decision = decision

    async def decide(self, action: PendingAction) -> Decision:
        return self.decision


class PromptGate:
    """Pergunta y/n no terminal. Entrada vazia, EOF ou qualquer outra coisa nega."""

    def __init__(
        self,
        ask: Callable[[str], str] | None = None,
        say: Callable[[str], None] = print,
    ) -> None:
        self._ask = ask or (lambda prompt: input(prompt))  # resolve `input` na hora do uso
        self._say = say

    async def decide(self, action: PendingAction) -> Decision:
        self._say(f"\n[aprovação] {action.worker}: {action.description}")
        for key, value in action.payload.items():
            self._say(f"  {key}: {value}")
        try:
            answer = await asyncio.to_thread(self._ask, "Aprovar? [y/N] ")
        except EOFError:
            return Decision.DENY
        return (
            Decision.APPROVE
            if answer.strip().lower() in {"y", "yes", "s", "sim"}
            else Decision.DENY
        )
