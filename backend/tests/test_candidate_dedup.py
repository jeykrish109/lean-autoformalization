import unittest
from app.services.candidate_dedup import group_candidates, structural_key


def code(body):
    return f"import Mathlib.Algebra.Ring.Parity\n\ntheorem cand1 : {body} := by\n  sorry"


class DedupTests(unittest.TestCase):
    def test_product(self):
        codes = [code(f"∀ {binder}, {body}")
                 for body in ("Odd m → Odd n → Odd (m * n)", "Odd m → Odd (m * n)")
                 for binder in ("(m : ℕ) (n : ℕ)", "m n : ℕ")]
        self.assertEqual(group_candidates(codes), ([codes[0], codes[2]], [[1, 2], [3, 4]]))

    def test_alpha(self):
        a, b = code("∀ n : ℕ, Odd n"), code("∀ x : ℕ, Odd x")
        self.assertIsNotNone(structural_key(a))
        self.assertEqual(structural_key(a), structural_key(b))
        self.assertEqual(len(group_candidates([a, b])[0]), 2)

    def test_scope(self):
        a = structural_key(code("∀ n : ℕ, ∃ m : ℕ, m > n"))
        self.assertIsNotNone(a)
        self.assertEqual(a, structural_key(code("∀ x : ℕ, ∃ y : ℕ, y > x")))
        self.assertNotEqual(a, structural_key(code("∀ n : ℕ, ∃ m : ℕ, n > m")))

    def test_separate(self):
        cases = [code(p) for p in ("∀ n : ℕ, Odd n", "∃ n : ℕ, Odd n", "∀ n : ℤ, Odd n",
                                   "∀ n : ℕ, Odd (n + 1)", "∀ n : ℕ, Odd (n * 1)")]
        self.assertEqual(group_candidates(cases)[0], cases)

    def test_unknown(self):
        bad = code("∀ n : ℕ, Unknown n")
        self.assertIsNone(structural_key(bad))
        self.assertEqual(group_candidates([bad, bad])[1], [[1], [2]])
