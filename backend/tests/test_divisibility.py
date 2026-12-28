import unittest

from app.models.schemas import StructuredTheorem
from app.services.candidate_generation.divisibility import normalize_divisibility


def make(conclusion, hypothesis=None, quantifier="forall"):
    return StructuredTheorem(
        domain="natural numbers", variables=[{"name": "n", "type": "Nat"}],
        quantifiers=[quantifier], conclusion=conclusion,
        hypotheses=[{"name": "h", "statement": hypothesis}] if hypothesis else [],
    )


class DivisibilityTests(unittest.TestCase):
    def test_forward(self):
        s = make("Divides 3 n", "Divides 6 n")
        text = "Every natural number divisible by six is divisible by three."
        r = normalize_divisibility(text, s)
        self.assertEqual(r.hypotheses[0].statement, "6 ∣ n")
        self.assertEqual(r.conclusion, "3 ∣ n")
        self.assertEqual(s.conclusion, "Divides 3 n")
        self.assertEqual(normalize_divisibility(text, r), r)

    def test_duplicate(self):
        s = make("Odd n → DivisibleByThree n", "Odd n")
        r = normalize_divisibility("Every odd natural number is divisible by three.", s)
        self.assertEqual(r.conclusion, "3 ∣ n")
        self.assertEqual(r.hypotheses, s.hypotheses)

    def test_reverse(self):
        s = make("Divides n 15", "Divides n 3 ∧ Divides n 5")
        r = normalize_divisibility("If divisible by 3 and divisible by 5, then divisible by 15.", s)
        self.assertEqual(r.conclusion, "15 ∣ n")
        self.assertEqual(r.hypotheses[0].statement, "3 ∣ n ∧ 5 ∣ n")

    def test_exists(self):
        s = make("n > 15 ∧ Divides 7 n", quantifier="exists")
        r = normalize_divisibility("There exists a number above 15 divisible by 7.", s)
        self.assertEqual(r.conclusion, "n > 15 ∧ 7 ∣ n")
        self.assertEqual(r.quantifiers, ["exists"])

    def test_no_guess(self):
        s = make("Divides n 3")
        for text in ["n divides 3", "n is divisible by 5", "n is divisible by 3 + 1"]:
            self.assertEqual(normalize_divisibility(text, s), s)
        for expr in ["Divides n 3 + 1", "Divides 3 m", "3 ∣ n", "Odd n"]:
            s = make(expr)
            self.assertEqual(normalize_divisibility("n is divisible by 3", s), s)
