import unittest
from pathlib import Path
from subprocess import CompletedProcess
from unittest.mock import Mock, patch

from app.models.schemas import FormalizeRequest, StructuredTheorem
from app.services.candidate_generator import CandidateGenerator
from app.services.counterexample_validator import CounterexampleValidator
from app.services.formalizer import Formalizer
from app.services.hybrid import DirectGenerator, direct_candidate, pool
from app.services.lean_validator import LeanValidator
from app.services.ranking import CandidateRanker
from app.services.retriever import Retriever
from app.services.semantic_validator import SemanticValidator


def raw(prop):
    return f"import Mathlib\n\ntheorem generated : {prop} := by\n  sorry"


class Hybrid(unittest.TestCase):
    def test_messages(self):
        messages = DirectGenerator(None, None).build_messages("query")
        self.assertEqual([m["role"] for m in messages],
                         ["system", "user", "assistant", "user", "assistant", "user"])
        self.assertEqual(messages[-1]["content"], "query")

    def test_guard(self):
        for text in ["", raw("True") + "\n#eval 1", raw("by sorry"),
                     raw("Odd n") + "\n" + raw("True"), raw("True -- comment")]:
            with self.assertRaises(ValueError):
                direct_candidate(text)

    def test_fence(self):
        code = direct_candidate("```lean4\n" + raw("∀ n : ℕ, Odd n") + "\n```")
        self.assertIn("Mathlib.Algebra.Ring.Parity", code)

    def test_merge(self):
        a = direct_candidate(raw("∀ n : ℕ, Odd n"))
        b = direct_candidate(raw("∀ x : ℕ, Even x"))
        codes, groups, origins, issue = pool([a, b, a], raw("∀ x : ℕ, Odd x"))
        self.assertIsNone(issue)
        self.assertEqual(groups, [[1, 2, 4], [3]])
        self.assertEqual(origins["cand1"], ["fewshot", "structured"])
        self.assertIn("theorem cand2", codes[1])

    def test_direct_only(self):
        self.assertEqual(pool([], raw("True"))[2], {"cand1": ["fewshot"]})
        self.assertEqual(pool([], "")[0], [])

    def pipeline(self, output, mode="hybrid", *, text="Every natural number is odd.",
                 prefer_even=False, fail_direct=False):
        f = Formalizer.__new__(Formalizer)
        f.tokenizer = f.model = None
        s = StructuredTheorem(domain="natural numbers", variables=[{"name":"n","type":"Nat"}],
                              quantifiers=["forall"], hypotheses=[], conclusion="Odd n")
        f.candidate_generator = CandidateGenerator(None, None)
        f.candidate_generator.extract_structure = Mock(return_value=s)
        f.retriever = Retriever()
        f.lean_validator = LeanValidator(Path("."))
        f.lean_validator.typecheck_candidate = Mock(return_value=CompletedProcess([], 0, "", ""))
        f.lean_validator.check_equivalence_pairs = Mock(return_value=[])
        f.counterexample_validator = CounterexampleValidator()
        f.ranker = CandidateRanker()
        v = f.semantic_validator = SemanticValidator(None, None)
        v.backtranslate = Mock(return_value="Every natural number is odd.")
        v.extract_text_schema = Mock(return_value=v.extract_original_schema("", s))
        v.compare_schemas = Mock(return_value=(1.0, "same"))
        v.judge_equivalence = Mock(return_value=("Equivalent", "same"))
        if prefer_even:
            v.backtranslate.side_effect = lambda code: "even" if "Even n" in code else "odd"
            v.judge_equivalence.side_effect = lambda _, back: (
                "Equivalent" if back == "even" else "Contradictory", "compared with English"
            )
        if fail_direct:
            f.lean_validator.typecheck_candidate.side_effect = lambda filename, code: (
                CompletedProcess([], int("theorem cand1" in code), "", "")
            )
        with patch.object(DirectGenerator, "generate", return_value=output) as direct:
            result = f.formalize(FormalizeRequest(theorem=text,
                                                  sampling_mode=mode))
            self.assertEqual(direct.call_count, int(mode == "hybrid"))
        return result

    def test_bad_direct_falls_back(self):
        result = self.pipeline("invalid")
        self.assertTrue(result.direct_issue)
        self.assertIsNotNone(result.best_candidate)
        self.assertEqual(result.sampling_decision.mode, "hybrid")

    def test_counterexample_applies(self):
        result = self.pipeline(raw("∀ n : ℕ, Even n"))
        self.assertEqual(result.candidate_origins["cand1"], ["fewshot"])
        self.assertNotEqual(result.best_candidate.candidate_id, "cand1")
        direct = next(c for c in result.candidates if c.candidate_id == "cand1")
        self.assertTrue(direct.soft_warnings)
        self.assertFalse(direct.rejection_reasons)
        self.assertEqual(result.eligible_count, 2)

    def test_fast_unchanged(self):
        result = self.pipeline("unused", "fast")
        self.assertIsNone(result.candidate_origins)
        self.assertNotIn("direct_generation_ms", result.timings)

    def test_explicit_integer_beats_incorrect_nat_extraction(self):
        result = self.pipeline(raw("∀ n : ℤ, Odd n"), text="Every integer is odd.")
        best = result.best_candidate
        self.assertEqual(best.candidate_id, "cand1")
        self.assertEqual(result.eligible_count, 2)
        self.assertFalse(best.domain_matches_expected)
        self.assertFalse(best.rejection_reasons)
        self.assertTrue(best.soft_warnings)
        self.assertEqual(best.ranking_points["extracted_domain"], -2)
        self.assertEqual(best.score, sum(best.ranking_points.values()))

    def test_english_judge_can_outweigh_bounded_disagreement(self):
        result = self.pipeline(raw("∀ n : ℕ, Even n"),
                               text="Every natural number is even.", prefer_even=True)
        self.assertEqual(result.best_candidate.candidate_id, "cand1")
        self.assertEqual(result.best_candidate.ranking_points["bounded_disagreement"], -3)
        self.assertTrue(result.best_candidate.soft_warnings)
        self.assertEqual(result.semantic_label, "Equivalent")
        self.assertEqual(result.initial_candidate_id, "cand2")

    def test_failed_lean_stays_rejected(self):
        result = self.pipeline(raw("∀ n : ℤ, Odd n"), fail_direct=True)
        direct = next(c for c in result.candidates if c.candidate_id == "cand1")
        self.assertFalse(CandidateRanker.eligible(direct))
        self.assertIn("Lean typecheck failed", direct.rejection_reasons)
        self.assertEqual(result.best_candidate.candidate_id, "cand2")
        self.assertEqual(result.eligible_count, 1)

    def test_mixed_domain_no_hint(self):
        from app.services.hybrid_ranking import explicit_domain_points
        self.assertEqual(explicit_domain_points("An integer and a real number",
                                               raw("∀ n : ℤ, Odd n")), 0)

    def test_domain_warning_cannot_clear_safety_flags(self):
        result = self.pipeline(raw("∀ n : ℤ, Odd n"))
        direct = next(c for c in result.candidates if c.candidate_id == "cand1")
        self.assertTrue(CandidateRanker.eligible(direct))
        for name in ["uses_admit", "uses_axiom", "has_trivial_assumption"]:
            self.assertFalse(CandidateRanker.eligible(direct.model_copy(update={name: True})))
        self.assertFalse(CandidateRanker.eligible(direct.model_copy(update={"soft_warnings": []})))

    def test_direct_survives_shortlist(self):
        from app.services.hybrid_ranking import judge_pool
        from app.services.pipeline_timing import PipelineTimingTracker
        result = self.pipeline(raw("∀ n : ℤ, Odd n"))
        direct = next(c for c in result.candidates if c.candidate_id == "cand1")
        base = result.best_candidate
        ranked = [base.model_copy(update={"candidate_id": f"cand{i}"}) for i in (2,3,4)]
        validator = Mock()
        validator.backtranslate.return_value = "Every integer is odd."
        validator.judge_equivalence.return_value = ("Equivalent", "matches")
        validator.extract_text_schema.side_effect = ValueError("bad schema")
        _, evidence, _ = judge_pool(ranked + [direct], result.candidate_origins, validator,
                                    PipelineTimingTracker(), "text", result.original_semantic_schema)
        self.assertEqual(len(evidence), 3)
        self.assertEqual(evidence[-1].candidate_id, "cand1")
        self.assertEqual(evidence[-1].label, "Equivalent")
        self.assertTrue(evidence[-1].issue)
