from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from typing import Protocol, Sequence

from coding_agent_harness.core.contracts import Observation


MAX_CRITERIA = 20
MAX_CRITERION_CHARS = 500
MAX_OBSERVATION_CHARS = 16000
MAX_CHANGED_PATHS = 100
MAX_FACT_CHARS = 600


class GoalEvidenceError(ValueError):
    def __init__(self, *, code: str = "goal_evidence_invalid") -> None:
        super().__init__(code)
        self.code = code


@dataclass(frozen=True)
class GoalEvidenceItem:
    tool_name: str
    content: str
    content_hash: str
    facts: tuple[str, ...]


@dataclass(frozen=True)
class GoalEvidenceEvaluation:
    satisfied_criteria: tuple[str, ...]
    missing_criteria: tuple[str, ...]
    evidence: tuple[GoalEvidenceItem, ...]
    evidence_hash: str
    progress_signature: str

    @property
    def evidence_count(self) -> int:
        return len(self.evidence)


class GoalEvidenceEvaluator(Protocol):
    def evaluate(
        self,
        *,
        criteria: Sequence[str],
        observations: Sequence[Observation],
    ) -> GoalEvidenceEvaluation:
        ...


class DeterministicGoalEvidenceEvaluator:
    def evaluate(
        self,
        *,
        criteria: Sequence[str],
        observations: Sequence[Observation],
    ) -> GoalEvidenceEvaluation:
        normalized_criteria = self._validate_criteria(criteria)
        evidence = tuple(
            self._evidence_item(observation)
            for observation in observations
            if observation.ok
        )
        facts = {fact for item in evidence for fact in item.facts}
        searchable = tuple(self._normalize_text(item.content) for item in evidence)

        satisfied: list[str] = []
        missing: list[str] = []
        for criterion in normalized_criteria:
            if self._criterion_satisfied(criterion, facts=facts, searchable=searchable):
                satisfied.append(criterion)
            else:
                missing.append(criterion)

        evidence_payload = [
            {
                "tool_name": item.tool_name,
                "content_hash": item.content_hash,
                "facts": list(item.facts),
            }
            for item in evidence
        ]
        evidence_hash = self._hash(evidence_payload)
        progress_signature = self._hash(
            {
                "satisfied": satisfied,
                "missing": missing,
            }
        )
        return GoalEvidenceEvaluation(
            satisfied_criteria=tuple(satisfied),
            missing_criteria=tuple(missing),
            evidence=evidence,
            evidence_hash=evidence_hash,
            progress_signature=progress_signature,
        )

    def _validate_criteria(self, criteria: Sequence[str]) -> tuple[str, ...]:
        if not 1 <= len(criteria) <= MAX_CRITERIA:
            raise GoalEvidenceError()
        normalized: list[str] = []
        for criterion in criteria:
            if not isinstance(criterion, str):
                raise GoalEvidenceError()
            value = criterion.strip()
            if not value or len(value) > MAX_CRITERION_CHARS:
                raise GoalEvidenceError()
            if value.casefold().startswith("fact:") and not value[5:].strip():
                raise GoalEvidenceError()
            normalized.append(value)
        return tuple(normalized)

    def _evidence_item(self, observation: Observation) -> GoalEvidenceItem:
        if (
            not isinstance(observation.tool_name, str)
            or not observation.tool_name.strip()
            or len(observation.tool_name) > 128
            or not isinstance(observation.content, str)
            or len(observation.content) > MAX_OBSERVATION_CHARS
            or not isinstance(observation.metadata, dict)
        ):
            raise GoalEvidenceError()

        tool_name = observation.tool_name.strip().casefold()
        facts = {f"tool:{tool_name}:succeeded"}
        classification = observation.metadata.get("classification")
        if classification is not None:
            facts.add(f"classification:{self._bounded_fact_value(classification)}")
        purpose = observation.metadata.get("purpose")
        if (
            purpose is not None
            and isinstance(classification, str)
            and classification.casefold().endswith("_passed")
        ):
            facts.add(f"purpose:{self._bounded_fact_value(purpose)}:passed")

        changed_paths = observation.metadata.get("changed_paths", [])
        if not isinstance(changed_paths, list) or len(changed_paths) > MAX_CHANGED_PATHS:
            raise GoalEvidenceError()
        for path in changed_paths:
            facts.add(f"path_changed:{self._bounded_fact_value(path)}")

        return GoalEvidenceItem(
            tool_name=tool_name,
            content=observation.content,
            content_hash=hashlib.sha256(observation.content.encode("utf-8")).hexdigest(),
            facts=tuple(sorted(facts)),
        )

    def _criterion_satisfied(
        self,
        criterion: str,
        *,
        facts: set[str],
        searchable: tuple[str, ...],
    ) -> bool:
        if criterion.casefold().startswith("fact:"):
            expected = criterion[5:].strip().casefold()
            return expected in facts
        expected = self._normalize_text(criterion)
        return any(expected in content for content in searchable)

    def _bounded_fact_value(self, value: object) -> str:
        if not isinstance(value, str):
            raise GoalEvidenceError()
        normalized = value.strip().casefold()
        if not normalized or len(normalized) > MAX_FACT_CHARS:
            raise GoalEvidenceError()
        return normalized

    def _normalize_text(self, value: str) -> str:
        return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9._:/-]+", " ", value.casefold())).strip()

    def _hash(self, value: object) -> str:
        payload = json.dumps(value, sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(payload.encode("utf-8")).hexdigest()
