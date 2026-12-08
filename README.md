# agent-orchestrator

[![CI](https://github.com/Nathan-PA/agent-orchestrator/actions/workflows/ci.yml/badge.svg)](https://github.com/Nathan-PA/agent-orchestrator/actions/workflows/ci.yml)

Biblioteca Python pequena que demonstra um padrão de orquestração de agentes: **workers** agrupados em **pilares**, um **orquestrador** que executa um plano (sequencial e em paralelo limitado), um cliente de **LLM com fallback e cache**, e um **portão de aprovação humana** antes de qualquer efeito colateral.

Tudo roda offline com um `FakeLLM`. Nenhuma chamada de rede acontece a menos que você defina `ANTHROPIC_API_KEY`.

## Problema que resolve

Automações com LLM costumam virar um script único e frágil: uma chamada que falha derruba tudo, a mesma pergunta é paga duas vezes, e a ação final (enviar e-mail, publicar, cobrar) acontece sem ninguém ver. Este projeto separa essas responsabilidades:

- **Workers** pequenos e testáveis, com contrato explícito.
- **Plano** como grafo de dependências, validado antes de rodar.
- **Resiliência** por passo: timeout, retry com backoff exponencial, falha isolada.
- **LLM** atrás de uma interface: troca de provedor, fallback e cache sem mexer nos workers.
- **Aprovação humana** para tudo que tem efeito no mundo.
- **Rastro auditável**: log JSONL e relatório em Markdown.

## Arquitetura

```mermaid
flowchart LR
    CLI[CLI / código] --> P[Plan: grafo de passos]
    P --> O[Orchestrator]
    O -->|camadas + semáforo| W[Workers]
    R[(Registry<br/>pilares)] --> O
    W --> L[LLM client]
    L --> C[CachedLLM<br/>hash de conteúdo, disco]
    C --> F[FallbackLLM]
    F --> A[Anthropic]
    F --> K[FakeLLM]
    W -->|requires_approval| G{ApprovalGate}
    G -->|aprova| X[worker.execute]
    G -->|nega / dry-run| S[sem efeito]
    O --> J[(runlog.jsonl)]
    O --> M[report.md]
```

| Módulo | Papel |
|---|---|
| `worker.py` | `Worker` (classe base), `FunctionWorker`, `StepContext` |
| `registry.py` | `Registry`, decorator `register`, agrupamento por pilar |
| `models.py` | `Plan`, `Step`, `StepResult`, `PendingAction` (pydantic v2) |
| `orchestrator.py` | execução por camadas, paralelismo limitado, retry, timeout |
| `llm.py` | `FakeLLM`, `AnthropicProvider`, `FallbackLLM`, `CachedLLM` |
| `cache.py` | cache em disco por SHA-256 do pedido |
| `approval.py` | `StaticGate`, `PromptGate` |
| `runlog.py`, `report.py` | log JSONL e relatório Markdown |

## Instalação e demonstração

Requer Python 3.12 ou superior.

```bash
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -e ".[dev]"

python -m agent_orchestrator demo                  # pergunta y/n antes do "envio"
python -m agent_orchestrator demo --auto-approve   # aprova sozinho
python -m agent_orchestrator demo --dry-run        # mostra a ação sem executar
python -m agent_orchestrator workers               # lista workers por pilar
```

A demonstração roda `summarize_text` e `extract_keywords` em paralelo, depois `draft_email`, que depende dos dois e exige aprovação. Saída em `demo-output/`: `runlog.jsonl`, `report.md` e `cache/`. Rodar de novo mostra acertos de cache no relatório.

Para usar o provedor real: `pip install -e ".[anthropic]"`, defina `ANTHROPIC_API_KEY` (e, opcionalmente, `ANTHROPIC_MODEL`, padrão `claude-haiku-5-5`) e use o comando `run` com um plano em JSON. Nesse modo a cadeia é Anthropic, depois `FakeLLM`; o campo `provider` de cada resposta registra quem respondeu.

```bash
python -m agent_orchestrator run plano.json --import meu_pacote.workers
```

## Como escrever um worker

Por função:

```python
from agent_orchestrator import StepContext, register
from agent_orchestrator import LLMRequest


@register(name="translate", pillar="texto", timeout_s=20, max_retries=2)
async def translate(ctx: StepContext) -> dict:
    reply = await ctx.llm.complete(
        LLMRequest(prompt=ctx.require("text"), system="Traduza para inglês.")
    )
    return {"translation": reply.text}
```

Por classe, com aprovação:

```python
from agent_orchestrator import PendingAction, Worker, WorkerOutput, register


@register
class Publish(Worker):
    name = "publish"
    pillar = "saida"
    requires_approval = True

    async def run(self, ctx):
        post = ctx.upstream_value("translation", "")
        return WorkerOutput(
            data={"post": post},
            action=PendingAction(description="Publicar o texto", payload={"post": post}),
        )

    async def execute(self, action):  # só roda se alguém aprovar
        ...
        return {"published": True}
```

Montando e rodando um plano:

```python
plan = Plan(
    name="exemplo",
    inputs={"text": "Olá"},
    steps=[
        Step(id="t", worker="translate"),
        Step(id="p", worker="publish", depends_on=["t"]),
    ],
)
result = await Orchestrator(llm, gate=StaticGate(Decision.APPROVE)).run(plan)
```

Regras do contexto: `ctx.params` vem do passo, `ctx.inputs` do plano, `ctx.upstream` traz as saídas dos passos de que ele depende.

## Decisões de projeto

- **Portão de aprovação.** O worker apenas *propõe* a ação (`PendingAction`); quem decide é o gate, e `execute` só roda após aprovação. O padrão do orquestrador é negar. `--dry-run` permite ensaiar o fluxo inteiro sem efeito. Perguntas simultâneas são serializadas para não embaralhar o terminal.
- **Cache por hash de conteúdo.** Chamadas de LLM são lentas e pagas; o mesmo pedido gera a mesma chave (SHA-256 do JSON canônico). Um arquivo por chave em disco torna o cache inspecionável e dispensa serviço externo. Entrada corrompida vale como falha de cache.
- **Cadeia de fallback.** Provedores caem ou limitam taxa. A cadeia tenta em ordem e só falha se todos falharem, com todos os erros no motivo. O cache fica por fora da cadeia: uma resposta de qualquer provedor é reaproveitada.
- **Camadas topológicas.** Passos da mesma camada rodam em paralelo, limitados por semáforo. Falha em um passo marca os dependentes como `skipped`, sem derrubar ramos independentes.
- **Retry com backoff e timeout por worker.** Cada worker declara seu `timeout_s` e `max_retries`; o atraso dobra a cada tentativa. O `sleep` é injetável, então os testes não esperam.
- **Log JSONL.** Um evento por linha, fácil de filtrar com ferramentas comuns e de anexar a um sistema de observabilidade.

## Limitações

- Camadas esperam o passo mais lento da camada anterior; um escalonador por prontidão seria mais eficiente.
- Estado da execução fica em memória: não há retomada após queda.
- O cache não tem expiração nem limite de tamanho, e a chave não inclui a versão do modelo (use `namespace` para isso).
- O `retry` não distingue erros transitórios de definitivos.
- O contexto entre passos é um dicionário simples, não um esquema validado por passo.
- Sem custos, tokens ou streaming; sem autenticação no gate (o prompt é local).
- É um projeto de demonstração, não um framework de produção.

## Desenvolvimento

```bash
pytest --cov=agent_orchestrator
ruff check .
```

## Licença

MIT. Veja [LICENSE](LICENSE).
