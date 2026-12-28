import unittest
from subprocess import CompletedProcess
from app.models.schemas import StructuredTheorem, SemanticSchema
from app.services.candidate_generation.connectives import normalize_connectives
from app.services.import_retry import should_retry_import
from app.services.backtranslation_normalization import normalize_backtranslation
from app.services.semantic_validator import SemanticValidator


class FinishTests(unittest.TestCase):
    def setUp(self):
        self.s = StructuredTheorem(domain="unknown", variables=[], hypotheses=[], quantifiers=[], conclusion="True")
        self.b = SemanticSchema(objects=[], variable_types=[], quantifiers=[], assumptions=["odd a,"], conclusion="unknown.")
        self.code = "import Mathlib.Data.Nat.Basic\n\ntheorem test : True := by trivial"

    def test_iff(self):
        self.assertEqual(normalize_connectives("An integer is negative if and only if it is nonzero.",self.s).conclusion, "z < 0 ↔ z ≠ 0")

    def test_square(self):
        self.assertEqual(normalize_connectives("Every integer is even if and only if its square is odd.",self.s).conclusion, "Even z ↔ Odd (z ^ 2)")

    def test_no(self):
        self.assertEqual(normalize_connectives("No integer is both negative and positive.",self.s).conclusion, "¬ (z < 0 ∧ z > 0)")

    def test_number(self):
        self.assertEqual(normalize_connectives("No real number has square 25.",self.s).conclusion, "¬ (x ^ 2 = 25)")

    def test_abstain(self):
        for t in ("No real number is both even and odd.", "No integer has square one or two.", "An integer is positive if it is nonzero."):
            self.assertEqual(normalize_connectives(t,self.s),self.s)

    def test_retry(self):
        for msg in ("unknown identifier 'x'", "unexpected token '!'", "failed to synthesize"):
            self.assertTrue(should_retry_import(self.code,CompletedProcess([],1,"",msg)))

    def test_skip(self):
        for rc,msg in [(124,"unknown identifier"),(0,"unknown constant"),(1,"unexpected token ','"),(1,"type mismatch")]:
            self.assertFalse(should_retry_import(self.code,CompletedProcess([],rc,msg,"")))

    def test_full(self):
        self.assertFalse(should_retry_import("import Mathlib\n",CompletedProcess([],1,"unknown identifier","")))

    def test_pair(self):
        t = "For all natural numbers a and b, if both a and b are odd, then their sum a + b is even."
        r = normalize_backtranslation(t,self.b)
        self.assertEqual(r.assumptions,["odd a","odd b"])
        self.assertEqual(r.conclusion,"even (a + b)")
        self.assertEqual(normalize_backtranslation(t.replace("sum","product"),self.b).conclusion,"unknown")

    def test_nested(self):
        t = "For every natural number a, there exists a natural number b such that b is less than a."
        r = normalize_backtranslation(t,self.b)
        self.assertEqual(r.nested_quantifiers,["exists"])
        self.assertEqual(r.conclusion,"∃ b : ℕ, b < a")

    def test_punctuation(self):
        self.assertEqual(normalize_backtranslation("Other",self.b).assumptions,["odd a"])
        self.assertEqual(self.b.assumptions,["odd a,"])

    def test_distinct_variables(self):
        v = SemanticValidator(None,None)
        self.assertNotEqual(v._normalize_math_text("m = n + m"),v._normalize_math_text("m = n + n"))
