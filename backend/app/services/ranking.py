from app.services.lean_validator import DOMAIN_MISMATCH
from app.models.schemas import CandidateCheckResult, CounterexampleCheckResult


class CandidateRanker:
    def cluster_support_bonus(self, cluster_size: int | None) -> int:
        if cluster_size is None:
            return 0
        if cluster_size >= 3:
            return 10
        if cluster_size == 2:
            return 5
        return 0

    def rerank_with_cluster_support(
        self,
        candidates: list[CandidateCheckResult],
    ) -> list[CandidateCheckResult]:
        updated_candidates: list[CandidateCheckResult] = []

        for candidate in candidates:
            bonus = self.cluster_support_bonus(candidate.equivalence_cluster_size)
            updated_candidates.append(
                CandidateCheckResult(
                    candidate_id=candidate.candidate_id,
                    lean_code=candidate.lean_code,
                    compiles=candidate.compiles,
                    stdout=candidate.stdout,
                    stderr=candidate.stderr,
                    score=candidate.score + bonus,
                    parse_ok=candidate.parse_ok,
                    typecheck_ok=candidate.typecheck_ok,
                    uses_sorry=candidate.uses_sorry,
                    uses_admit=candidate.uses_admit,
                    uses_axiom=candidate.uses_axiom,
                    has_trivial_assumption=candidate.has_trivial_assumption,
                    domain_matches_expected=candidate.domain_matches_expected,
                    rejection_reasons=candidate.rejection_reasons,
                    equivalence_cluster_id=candidate.equivalence_cluster_id,
                    equivalence_cluster_size=candidate.equivalence_cluster_size,
                )
            )

        updated_candidates.sort(key=lambda candidate: candidate.score, reverse=True)
        return updated_candidates

    def counterexample_penalty(self, result: CounterexampleCheckResult | None, ):
        if result is None:
            return 0

        if not result.tested:
            return 0

        if result.passed:
            return 0

        return 100

    def rerank_candidates(self, candidates: list[CandidateCheckResult], counterexample_checks: list[CounterexampleCheckResult]) -> list[CandidateCheckResult]:
        checks = {result.candidate_id: result for result in counterexample_checks}

        updated_candidates = []

        for candidate in candidates:
            result = checks.get(candidate.candidate_id)

            reasons = list(candidate.rejection_reasons)

            if result and result.tested and not result.passed:
                reasons.append(
                    "Bounded disagreement with extracted structure"
                )

            score = (
                candidate.score
                + self.cluster_support_bonus(
                    candidate.equivalence_cluster_size
                )
                - self.counterexample_penalty(result)
            )

            updated_candidates.append(
                candidate.model_copy(
                    update={
                        "score": score,
                        "rejection_reasons": reasons,
                    }
                )
            )

        updated_candidates.sort(
            key=lambda c: (self.eligible(c), c.score),
            reverse=True,
        )

        return updated_candidates

    @staticmethod
    def eligible(candidate: CandidateCheckResult) -> bool:
        return (
            candidate.compiles
            and candidate.parse_ok
            and candidate.typecheck_ok
            and (candidate.domain_matches_expected or DOMAIN_MISMATCH in candidate.soft_warnings)
            and not candidate.rejection_reasons
            and not candidate.uses_axiom
            and not candidate.uses_admit
            and not candidate.has_trivial_assumption
        )

    def select_best(self, ranked: list[CandidateCheckResult]) -> CandidateCheckResult | None:
        return next((candidate for candidate in ranked if self.eligible(candidate)), None)
