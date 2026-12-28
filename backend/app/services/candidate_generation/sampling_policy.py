from dataclasses import dataclass
from typing import Literal

from app.models.schemas import StructuredTheorem


SamplingMode = Literal["fast", "adaptive", "full"]


@dataclass(frozen=True)
class SamplingBudget:
    num_candidates: int
    max_new_tokens: int
    reason: str


class SamplingPolicy:

    def select_budget(
        self,
        mode: SamplingMode,
        structured: StructuredTheorem,
        usable: bool,
        consistent: bool,
    ) -> SamplingBudget:

        if mode == "fast":
            return SamplingBudget(
                num_candidates=0,
                max_new_tokens=0,
                reason="Fast mode",
            )

        if mode == "full":
            return SamplingBudget(
                num_candidates=6,
                max_new_tokens=512,
                reason="Full search mode",
            )

        if not usable or not consistent:
            return SamplingBudget(
                num_candidates=6,
                max_new_tokens=512,
                reason="Structural consistency checks failed",
            )

        complexity = self.estimate_complexity(structured)

        if complexity <= 2:
            return SamplingBudget(
                num_candidates=0,
                max_new_tokens=0,
                reason="Low structural complexity",
            )

        if complexity <= 5:
            return SamplingBudget(
                num_candidates=2,
                max_new_tokens=256,
                reason="Moderate structural complexity",
            )

        return SamplingBudget(
            num_candidates=6,
            max_new_tokens=512,
            reason="High structural complexity",
        )

    def estimate_complexity(
        self,
        structured: StructuredTheorem,
    ) -> int:

        complexity = 0

        complexity += max(
            0, len(structured.variables) - 1
        )

        complexity += max(
            0, len(structured.hypotheses) - 1
        )

        complexity += 2 * max(
            0, len(structured.quantifiers) - 1
        )

        expressions = [
            hypothesis.statement
            for hypothesis in structured.hypotheses
        ]

        expressions.append(structured.conclusion)

        for expression in expressions:

            complexity += 3 * (
                expression.count("∀")
                + expression.count("∃")
            )

            complexity += 2 * expression.count("↔")
            complexity += expression.count("∨")
            complexity += expression.count("∧")
            complexity += expression.count("¬")

        if any(
            q == "exists_unique"
            for q in structured.quantifiers
        ):
            complexity += 2

        return complexity