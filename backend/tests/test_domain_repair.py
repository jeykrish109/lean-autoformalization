import unittest

from app.models.schemas import StructuredTheorem
from app.services.candidate_generation.domain_repair import preserve_domain


def make(body, typ=None):
    return StructuredTheorem(
        domain="Int", variables=[{"name": "n", "type": typ}] if typ else [],
        quantifiers=["forall"], hypotheses=[], conclusion=body,
    )


class DomainTests(unittest.TestCase):
    def test_inline_binder(self):
        text = "Every natural number equals its square."
        old = make("∀ n ∈ Nat, n = n^2")
        fixed = preserve_domain(text, old)
        self.assertEqual(fixed.variables[0].model_dump(), {"name": "n", "type": "Nat"})
        self.assertEqual(fixed.conclusion, "n = n^2")
        self.assertEqual(preserve_domain(text, fixed), fixed)
        self.assertFalse(old.variables)

    def test_wrong_sample(self):
        old = make("n = n^2", "Int")
        fixed = preserve_domain("Every natural number equals its square.", old)
        self.assertEqual(fixed.variables[0].type, "Nat")
        self.assertEqual(fixed.domain, "Nat")
        self.assertEqual(old.variables[0].type, "Int")

    def test_other_domains(self):
        for noun, typ in [("integer", "Int"), ("real number", "Real"), ("rational number", "Rat")]:
            fixed = preserve_domain(f"Every {noun} is positive.", make("n > 0", "Nat"))
            self.assertEqual(fixed.variables[0].type, typ)

    def test_ambiguous(self):
        s = make("n > 0", "Int")
        for text in ["Every number is positive.", "Every natural number is an integer.",
                     "For every natural number there exists a larger one."]:
            self.assertEqual(preserve_domain(text, s), s)

    def test_scope(self):
        for s in [make("∀ n ∈ S, n > 0"), make("∃ m : ℤ, m > n", "Int"),
                  make("∀ n ∈ Nat, ∀ m : ℕ, n > m"), make("(n : ℤ) > 0", "Int")]:
            self.assertEqual(preserve_domain("Every natural number is positive.", s), s)
