"""Orquestração de agentes: workers, pilares, fallback de LLM, cache e aprovação humana."""

from .approval import ApprovalGate, Decision, PromptGate, StaticGate
from .cache import DiskCache
from .llm import (
    AnthropicProvider,
    CachedLLM,
    FakeLLM,
    FallbackLLM,
    LLMError,
    LLMProvider,
    LLMRequest,
    LLMResponse,
)
from .models import (
    PendingAction,
    Plan,
    PlanError,
    RunResult,
    Step,
    StepResult,
    StepStatus,
    WorkerOutput,
)
from .orchestrator import Orchestrator
from .registry import Registry, default_registry, register
from .report import render_report
from .runlog import RunLog
from .worker import FunctionWorker, StepContext, Worker

__all__ = [
    "AnthropicProvider",
    "ApprovalGate",
    "CachedLLM",
    "Decision",
    "DiskCache",
    "FakeLLM",
    "FallbackLLM",
    "FunctionWorker",
    "LLMError",
    "LLMProvider",
    "LLMRequest",
    "LLMResponse",
    "Orchestrator",
    "PendingAction",
    "Plan",
    "PlanError",
    "PromptGate",
    "Registry",
    "RunLog",
    "RunResult",
    "StaticGate",
    "Step",
    "StepContext",
    "StepResult",
    "StepStatus",
    "Worker",
    "WorkerOutput",
    "default_registry",
    "register",
    "render_report",
]
__version__ = "0.1.0"
