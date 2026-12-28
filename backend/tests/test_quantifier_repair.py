import unittest
from app.models.schemas import StructuredTheorem
from app.services.candidate_generation.quantifier_repair import normalize_quantifiers as fix


def make(body, names="", q="exists"):
    return StructuredTheorem(domain="natural numbers", quantifiers=[q], hypotheses=[],
        variables=[{"name": n, "type": "Nat"} for n in names], conclusion=body)


class QuantifierTests(unittest.TestCase):
    def test_unique(self):
        t = "There exists a unique natural number whose square is zero."
        s = make("ℕ, n^2 = 0", "n")
        r = fix(t, s)
        self.assertEqual((r.quantifiers, r.conclusion), (["exists_unique"], "n^2 = 0"))
        self.assertEqual(fix(t, r), r)
        self.assertEqual(s.quantifiers, ["exists"])

    def test_not_unique(self):
        s = make("n > 1", "n")
        self.assertEqual(fix("There exists a natural number greater than one.", s), s)

    def test_scope(self):
        t = ("For every integer x, there exist integers y and z such that "
             "y is less than x and z is greater than y.")
        r = fix(t, make("bad", "yz", "forall"))
        self.assertEqual(r.quantifiers, ["forall"])
        self.assertEqual(r.variables[0].name, "x")
        self.assertEqual(r.conclusion, "∃ y : ℤ, ∃ z : ℤ, y < x ∧ z > y")
        self.assertEqual(fix(t, r), r)

    def test_undeclared(self):
        t = "For each integer x there exist integers a and b such that a is less than x and b is greater than w."
        s = make("bad")
        self.assertEqual(fix(t, s), s)

    def test_interval(self):
        t = "Some rational number lies strictly between two and five."
        r = fix(t, make("ℚ, 2 < q < 5"))
        self.assertEqual(r.variables[0].type, "Rat")
        self.assertEqual(r.conclusion, "2 < q ∧ q < 5")
        s = make("ℚ, 2 < q < 6")
        self.assertEqual(fix(t, s), s)

    def test_keep_hypothesis(self):
        s = make("n = 0", "n").model_dump()
        s["hypotheses"] = [{"name": "h", "statement": "Odd n"}]
        s = StructuredTheorem.model_validate(s)
        self.assertEqual(fix("There exists a unique natural number that equals zero.", s), s)
