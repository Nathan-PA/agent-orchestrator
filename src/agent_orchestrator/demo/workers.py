"""Três workers fictícios do pilar `demo`, todos executáveis offline."""

from __future__ import annotations

from ..llm import LLMRequest
from ..models import PendingAction, WorkerOutput
from ..registry import register
from ..worker import StepContext, Worker


@register(name="summarize_text", pillar="demo", description="Resume um texto em poucas frases.")
async def summarize_text(ctx: StepContext) -> dict[str, str]:
    reply = await ctx.llm.complete(LLMRequest(prompt=ctx.require("text"), system="task:summarize"))
    return {"summary": reply.text, "provider": reply.provider}


@register(name="extract_keywords", pillar="demo", description="Extrai palavras-chave de um texto.")
async def extract_keywords(ctx: StepContext) -> dict[str, object]:
    reply = await ctx.llm.complete(LLMRequest(prompt=ctx.require("text"), system="task:keywords"))
    return {"keywords": [k.strip() for k in reply.text.split(",") if k.strip()]}


@register
class DraftEmail(Worker):
    """Redige um e-mail com o resumo e as palavras-chave; o envio exige aprovação."""

    name = "draft_email"
    pillar = "demo"
    description = "Redige um e-mail e propõe o envio (exige aprovação)."
    requires_approval = True

    async def run(self, ctx: StepContext) -> WorkerOutput:
        summary = ctx.upstream_value("summary", "")
        keywords = ", ".join(ctx.upstream_value("keywords", []))
        reply = await ctx.llm.complete(
            LLMRequest(prompt=f"{summary}\n\nPalavras-chave: {keywords}", system="task:email")
        )
        to = str(ctx.params.get("to", "destinatario@example.com"))
        draft = {"to": to, "subject": "Resumo do documento", "body": reply.text}
        return WorkerOutput(
            data=draft, action=PendingAction(description=f"Enviar e-mail para {to}", payload=draft)
        )

    async def execute(self, action: PendingAction) -> dict[str, object]:
        # A demonstração não envia nada: apenas simula a entrega.
        return {"simulated_delivery": action.payload["to"]}
