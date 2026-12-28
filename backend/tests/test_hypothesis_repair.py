import unittest

from app.models.schemas import StructuredTheorem
from app.services.candidate_generation.hypothesis_repair import recover_hypothesis


def sample(body="n > 1", typ="Nat"):
    return StructuredTheorem(domain=typ, variables=[{"name": "n", "type": typ}],
                             hypotheses=[], quantifiers=["forall"], conclusion=body)


class HypothesisTests(unittest.TestCase):
    def test_positive(self):
        text = "If a natural number is positive, then it exceeds one."
        s = sample()
        r = recover_hypothesis(text, s)
        self.assertEqual(r.hypotheses[0].statement, "n > 0")
        self.assertEqual(r.conclusion, s.conclusion)
        self.assertFalse(s.hypotheses)
        self.assertEqual(recover_hypothesis(text, r), r)

    def test_named(self):
        r = recover_hypothesis("If an integer n is negative then n is below one.", sample("n < 1","Int"))
        self.assertEqual(r.hypotheses[0].statement, "n < 0")

    def test_odd(self):
        r = recover_hypothesis("If a natural number is odd, then it exceeds one.", sample())
        self.assertEqual(r.hypotheses[0].statement, "Odd n")

    def test_no_guess(self):
        for text in ["If an integer is positive, then it exceeds one.",
                     "If a natural number is positive and even, then it exceeds one.",
                     "If a natural number m is positive then m exceeds one.",
                     "Every natural number exceeds one."]:
            self.assertEqual(recover_hypothesis(text, sample()), sample())

    def test_inline(self):
        s = sample("n > 0 → n > 1")
        self.assertEqual(recover_hypothesis("If a natural number is positive, then it exceeds one.", s), s)
