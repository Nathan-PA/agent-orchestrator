"""Respostas determinísticas do FakeLLM para a demonstração offline."""

from __future__ import annotations

import re
from collections import Counter

from ..llm import LLMRequest

STOPWORDS = {
    "a",
    "o",
    "e",
    "de",
    "da",
    "do",
    "em",
    "um",
    "uma",
    "para",
    "com",
    "que",
    "os",
    "as",
    "no",
    "na",
    "por",
    "se",
    "é",
    "the",
    "and",
    "of",
    "to",
    "in",
    "is",
    "for",
    "on",
}


def demo_responder(request: LLMRequest) -> str:
    """Simula um LLM usando regras simples, escolhidas pela tag `task:` do system prompt."""
    text = request.prompt
    if request.system == "task:summarize":
        sentences = re.split(r"(?<=[.!?])\s+", text.strip())
        return " ".join(sentences[:2])
    if request.system == "task:keywords":
        words = [w for w in re.findall(r"\w{4,}", text.lower()) if w not in STOPWORDS]
        return ", ".join(w for w, _ in Counter(words).most_common(5))
    if request.system == "task:email":
        return f"Olá,\n\nSegue um resumo para sua análise:\n\n{text}\n\nAtenciosamente."
    return f"[fake] {text[:60]}"
