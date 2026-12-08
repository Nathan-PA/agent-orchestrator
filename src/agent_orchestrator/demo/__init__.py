"""Pilar de demonstração. Importar este pacote registra os workers de exemplo."""

from __future__ import annotations

from ..models import Plan
from . import workers as workers  # noqa: F401  (efeito colateral: registro)

SAMPLE_TEXT = (
    "Orquestrar agentes exige separar o trabalho em passos pequenos e testáveis. "
    "Cada passo recebe contexto tipado, pode falhar sem derrubar o resto "
    "e deixa um rastro auditável. "
    "Efeitos colaterais, como enviar mensagens, "
    "devem passar por aprovação humana antes de acontecer."
)


def demo_plan(text: str = SAMPLE_TEXT, to: str = "destinatario@example.com") -> Plan:
    """Resumo e palavras-chave em paralelo; o e-mail depende dos dois."""
    from ..models import Step

    return Plan(
        name="demo",
        inputs={"text": text},
        steps=[
            Step(id="summary", worker="summarize_text"),
            Step(id="keywords", worker="extract_keywords"),
            Step(
                id="email",
                worker="draft_email",
                params={"to": to},
                depends_on=["summary", "keywords"],
            ),
        ],
    )
