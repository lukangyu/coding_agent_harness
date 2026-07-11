from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable, Protocol


class WorkerRuntime(Protocol):
    def run_user_message(self, content: str) -> Any:
        ...


WorkerRuntimeFactory = Callable[[str, int], WorkerRuntime]


@dataclass(frozen=True)
class WorkerExecutionOutcome:
    status: str
    final_message: str | None = None
    approval_id: str | None = None
    question_id: str | None = None


class WorkerRuntimeCoordinator:
    def __init__(self, runtime_factory: WorkerRuntimeFactory) -> None:
        self.runtime_factory = runtime_factory

    def execute(
        self,
        *,
        worker_thread_id: str,
        task: str,
        max_turns: int,
    ) -> WorkerExecutionOutcome:
        runtime = self.runtime_factory(worker_thread_id, max_turns)
        result = runtime.run_user_message(task)
        return WorkerExecutionOutcome(
            status=result.status,
            final_message=result.final_message,
            approval_id=result.approval_id,
            question_id=result.question_id,
        )
