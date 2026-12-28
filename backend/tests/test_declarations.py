import unittest

from app.models.schemas import StructuredTheorem
from app.services.candidate_generation.declarations import (
    finalize_structure, recover_declarations,
)


def make(*statements, conclusion="n + 0 = n", quantifiers=("forall",)):
    return StructuredTheorem(
        domain="natural numbers", variables=[], quantifiers=list(quantifiers),
        hypotheses=[{"name": f"h{i}", "statement": t} for i, t in enumerate(statements)],
        conclusion=conclusion,
    )


class DeclarationTests(unittest.TestCase):
    def test_nat(self):
        s = make("n : Nat")
        r = recover_declarations(s)
        self.assertEqual(r.variables[0].model_dump(), {"name": "n", "type": "Nat"})
        self.assertEqual(r.hypotheses, [])
        self.assertEqual(s.variables, [])
        self.assertEqual(recover_declarations(r), r)

    def test_real(self):
        s = make("x : ℝ", conclusion="x ^ 2 ≥ 0")
        s.domain = "real"
        r = recover_declarations(s)
        self.assertEqual(r.variables[0].type, "Real")
        self.assertEqual(r.conclusion, s.conclusion)

    def test_keep_assumptions(self):
        r = recover_declarations(make("n : Nat", "n > 0", "n : ℕ", "Odd n"))
        self.assertEqual(len(r.variables), 1)
        self.assertEqual([h.statement for h in r.hypotheses], ["n > 0", "Odd n"])

    def test_conflict(self):
        s = make("n : Nat", "n : ℤ")
        self.assertEqual(recover_declarations(s), s)

    def test_skip_ambiguous(self):
        for s in [make("n : Nat → True"), make("n : Foo"),
                  make("n : Nat", quantifiers=("forall", "exists")),
                  make("n : Nat", quantifiers=())]:
            self.assertEqual(recover_declarations(s), s)

    def test_composition(self):
        s = make("n : Nat", conclusion="Divides 3 n")
        self.assertEqual(finalize_structure("Every natural number is divisible by 3.", s).conclusion, "3 ∣ n")
