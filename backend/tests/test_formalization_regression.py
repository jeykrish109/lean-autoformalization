import unittest

from pathlib import Path
from subprocess import CompletedProcess
from unittest.mock import patch

from app.models.schemas import StructuredTheorem
from app.services.candidate_generator import CandidateGenerator
from app.services.counterexample_validator import CounterexampleValidator
from app.services.lean_validator import LeanValidator
from app.services.ranking import CandidateRanker

def statement(names, assumptions, conclusion):
    return StructuredTheorem(
        domain="Nat",
        quantifiers=["forall"],
        variables=[
            {"name": name, "type": "Nat"}
            for name in names
        ],
        hypotheses=[
            {"name": f"h{i}", "statement": assumption}
            for i, assumption in enumerate(assumptions)
        ],
        conclusion=conclusion,
    )


def theorem(body):
    return f"import Mathlib\n\ntheorem t : {body} := by\n  sorry"

class Regression(unittest.TestCase):

    def setUp(self):
        self.s = statement(
            "mn",
            ["Odd m", "Odd n"],
            "Odd (m * n)",
        )

        self.gen = CandidateGenerator(None, None)
        self.validator = LeanValidator(Path("."))
        self.ranker = CandidateRanker()

    def run_checks(self, structured, codes, status=0):

        with patch.object(
            self.validator,
            "typecheck_candidate",
            return_value=CompletedProcess(
                [], status, "", ""
            ),
        ):
            candidates = self.validator.validate_candidates(
                structured,
                codes,
            )

        checks = CounterexampleValidator().check_candidates(
            structured,
            candidates,
        )

        ranked = self.ranker.rerank_candidates(
            candidates,
            checks,
        )

        return ranked, checks

    def test_domains(self):

        valid_binders = [
            "m n : ℕ",
            "(m : Nat) (n : ℕ)",
            "m : Nat, ∀ n : Nat",
        ]

        invalid_binders = [
            "m : ℕ n : ℕ",
            "m n : ℤ",
            "n : ℕ",
            "(m : Nat) (n : Int)",
        ]

        for binder in valid_binders:
            self.assertTrue(
                self.validator.domain_matches_expected(
                    self.s,
                    theorem(f"∀ {binder}, True"),
                )
            )

        for binder in invalid_binders:
            self.assertFalse(
                self.validator.domain_matches_expected(
                    self.s,
                    theorem(f"∀ {binder}, True"),
                )
            )

    def test_render(self):

        state = self.gen._seed_state(self.s)

        self.assertEqual(
            self.gen._render_binder(self.s, state),
            "(m : ℕ) (n : ℕ)",
        )

        self.s.variables[1].type = "Int"

        self.assertEqual(
            self.gen._render_binder(self.s, state),
            "(m : ℕ) (n : ℤ)",
        )

    def test_missing_hypothesis_first(self):

        bad = theorem(
            "∀ m n : ℕ, Odd m → Odd (m * n)"
        )

        good = theorem(
            "∀ (m : ℕ) (n : ℕ), Odd m → Odd n → Odd (m * n)"
        )

        ranked, checks = self.run_checks(
            self.s,
            [bad, good],
        )

        self.assertEqual(
            checks[0].witness.assignment,
            {"m": 1, "n": 0},
        )

        self.assertTrue(checks[1].passed)

        self.assertEqual(
            self.ranker.select_best(ranked).lean_code,
            good,
        )

        self.assertIsNone(
            self.ranker.select_best(ranked[1:])
        )

    def test_failed_compile(self):

        ranked, _ = self.run_checks(
            self.s,
            self.gen.build_candidates(self.s),
            1,
        )

        self.assertIsNone(
            self.ranker.select_best(ranked)
        )

    def test_even_and_nested(self):

        examples = [
            statement(
                "n",
                ["Even n"],
                "Even (n ^ 2)",
            ),
            statement(
                "n",
                [],
                "∃ m : ℕ, m > n",
            ),
        ]

        for structured in examples:

            candidates = self.gen._beam_search_candidates(
                structured,
                [],
                8,
            )

            ranked, checks = self.run_checks(
                structured,
                candidates,
            )

            self.assertIsNotNone(
                self.ranker.select_best(ranked)
            )

            self.assertTrue(checks[0].passed)

    def test_both_universal_statements_false(self):

        structured = statement(
            "n",
            [],
            "n = 0",
        )

        _, checks = self.run_checks(
            structured,
            [theorem("∀ n : ℕ, n = 1")],
        )

        self.assertEqual(
            checks[0].witness.assignment,
            {"n": 0},
        )

    def test_structure_reuse(self):

        with patch.object(
            self.gen,
            "extract_structure",
            return_value=self.s,
        ) as mock_extract:

            with patch.object(
                self.gen,
                "extract_multiple_structures",
                return_value=[],
            ):

                candidates = self.gen.generate(
                    theorem_text=(
                        "The product of two odd natural numbers is odd."
                    ),
                    structured=self.s,
                    retrieved_context=[],
                    k=8,
                )

                mock_extract.assert_not_called()

                self.assertTrue(len(candidates) > 0)

    