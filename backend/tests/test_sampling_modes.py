import unittest
from unittest.mock import patch

from pydantic import ValidationError
from app.models.schemas import FormalizeRequest, StructuredTheorem
from app.services.candidate_generator import CandidateGenerator
from app.services.candidate_generation.sampling_policy import SamplingPolicy


class SamplingTests(unittest.TestCase):
    def setUp(self):
        self.s = StructuredTheorem(
            domain="natural numbers",
            variables=[{"name": n, "type": "Nat"} for n in "mn"],
            quantifiers=["forall"],
            hypotheses=[{"name": f"h{i}", "statement": f"Odd {n}"} for i,n in enumerate("mn")],
            conclusion="Odd (m * n)",
        )

    def test_request(self):
        self.assertEqual(FormalizeRequest(theorem="example").sampling_mode, "full")
        with self.assertRaises(ValidationError):
            FormalizeRequest(theorem="example", sampling_mode="unknown")

    def test_budgets(self):
        policy = SamplingPolicy()
        for mode, usable, consistent, expected in [
            ("fast", False, False, (0,0)), ("full", True, True, (6,512)),
            ("adaptive", True, True, (0,0)), ("adaptive", False, True, (6,512)),
            ("adaptive", True, False, (6,512)),
        ]:
            with self.subTest(mode=mode, usable=usable, consistent=consistent):
                b = policy.select_budget(mode, self.s, usable, consistent)
                self.assertEqual((b.num_candidates,b.max_new_tokens), expected)

    def test_nested_budgets(self):
        self.s.variables = self.s.variables[:1]
        self.s.hypotheses = []
        for body, expected in [("∃ n : ℕ, n > m", (2,256)),
                               ("∃ n : ℕ, ∃ k : ℕ, k > n ∧ n > m", (6,512))]:
            self.s.conclusion = body
            b = SamplingPolicy().select_budget("adaptive", self.s, True, True)
            self.assertEqual((b.num_candidates,b.max_new_tokens), expected)

    def test_reuse_and_sampling(self):
        gen = CandidateGenerator(None, None)
        text = "The product of two odd natural numbers is odd."
        for mode in ("fast", "adaptive", "full"):
            with self.subTest(mode=mode), patch.object(gen, "extract_structure") as base, \
                    patch.object(gen, "extract_multiple_structures", return_value=[]) as sample:
                log = []
                codes = gen.generate(text, self.s, [], 8, sampling_mode=mode, sampling_log=log)
                self.assertTrue(codes)
                base.assert_not_called()
                self.assertEqual(len(log),1)
                self.assertEqual(log[0].mode, mode)
                self.assertEqual(log[0].requested_candidates, 6 if mode == "full" else 0)
                if mode == "full":
                    sample.assert_called_once_with(text, num_candidates=6, max_new_tokens=512)
                else:
                    sample.assert_not_called()
