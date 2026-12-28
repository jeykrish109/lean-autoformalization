import unittest
from pathlib import Path
from subprocess import CompletedProcess
from unittest.mock import Mock, patch

from app.models.schemas import FormalizeRequest, StructuredTheorem
from app.services.candidate_generator import CandidateGenerator
from app.services.candidate_dedup import group_candidates
from app.services.counterexample_validator import CounterexampleValidator
from app.services.diversity import interleave
from app.services.formalizer import Formalizer
from app.services.lean_validator import LeanValidator
from app.services.model_json import decode_model_json, parse_judgment
from app.services.ranking import CandidateRanker
from app.services.retriever import Retriever
from app.services.semantic_validator import SemanticValidator


def code(i, prop):
    return f"import Mathlib.Algebra.Ring.Parity\n\ntheorem cand{i} : {prop} := by\n  sorry"


class Step19(unittest.TestCase):
    def setUp(self):
        self.s = StructuredTheorem(domain="Nat", variables=[{"name":"n","type":"Nat"}],
                                   quantifiers=["forall"], hypotheses=[], conclusion="Odd n")
        self.a = code(1, "∀ n : ℕ, Odd n")
        self.alias = code(2, "∀ x : ℕ, Odd x")
        self.b = code(3, "∀ x : ℕ, Even x")
        self.lean = LeanValidator(Path("."))
        self.gen = CandidateGenerator(None, None)

    def test_json(self):
        self.assertEqual(decode_model_json('Here: {"s":"a,}",} end'), {"s":"a,}"})
        self.assertEqual(decode_model_json('[{"x":1},{"x":',list),[{"x":1}])
        with self.assertRaises(ValueError):
            decode_model_json('{"truncated":')

    def test_judge(self):
        with self.assertRaises(ValueError):
            parse_judgment('{"label":"Probably","reason":"guess"}')
        self.assertEqual(parse_judgment('{"label":"Equivalent","reason":"ok",}'), ("Equivalent","ok"))

    def test_retry(self):
        with patch.object(self.gen,"_generate_structure_text",side_effect=["{", self.s.model_dump_json()]) as model:
            self.assertEqual(self.gen.extract_structure("Every natural number is odd.").conclusion,"Odd n")
            self.assertEqual(model.call_count,2)

    def test_retry_cap(self):
        with patch.object(self.gen,"_generate_structure_text",return_value="{}") as model:
            with self.assertRaisesRegex(ValueError,"two attempts"):
                self.gen.extract_structure("Example")
            self.assertEqual(model.call_count,2)

    def test_domain(self):
        self.assertTrue(self.lean.domain_matches_expected(self.s,self.alias))
        self.assertFalse(self.lean.domain_matches_expected(self.s,self.alias.replace("ℕ","ℤ")))
        self.assertFalse(self.lean.domain_matches_expected(self.s,self.alias.replace("x :","x y :")))

    def test_pointwise_renaming(self):
        with patch.object(self.lean,"typecheck_candidate",return_value=CompletedProcess([],0,"","")):
            c = self.lean.validate_candidates(self.s,[self.alias,self.b])
        checks = CounterexampleValidator().check_candidates(self.s,c)
        self.assertTrue(checks[0].passed)
        self.assertIsNotNone(checks[1].witness)

    def test_diversity(self):
        self.assertEqual(interleave([[self.a,self.alias],[self.b]],2),[self.a,self.b])
        self.assertEqual(group_candidates([self.a,self.alias,self.b],merge_alpha=True)[1],[[1,2],[3]])

    def pipeline(self, codes, labels, mode="adaptive", use_checks=True):
        f = Formalizer.__new__(Formalizer)
        f.candidate_generator = Mock()
        f.candidate_generator.extract_structure.return_value = self.s
        f.candidate_generator.generate.return_value = codes
        f.retriever = Retriever()
        f.lean_validator = self.lean
        f.counterexample_validator = CounterexampleValidator()
        if not use_checks:
            f.counterexample_validator.check_candidates = Mock(return_value=[])
        f.ranker = CandidateRanker()
        v = f.semantic_validator = SemanticValidator(None,None)
        v.backtranslate = Mock(side_effect=lambda code: "second" if code == self.b else "first")
        v.extract_text_schema = Mock(return_value=v.extract_original_schema("",self.s))
        v.compare_schemas = Mock(return_value=(1.0,"identical"))
        v.judge_equivalence = Mock(side_effect=labels)
        with patch.object(self.lean,"typecheck_candidate",return_value=CompletedProcess([],0,"","")), \
             patch.object(self.lean,"check_equivalence_pairs",return_value=[]):
            result = f.formalize(FormalizeRequest(theorem="Example",sampling_mode=mode))
        return result,v

    def test_adaptive_skip(self):
        r,v = self.pipeline([self.a],[])
        v.judge_equivalence.assert_not_called()
        self.assertIsNone(r.semantic_label)
        self.assertIn("Skipped",r.semantic_judge_reason)

    def test_no_skip_without_test(self):
        r,v = self.pipeline([self.a],[("Equivalent","ok")],use_checks=False)
        self.assertEqual(r.semantic_label,"Equivalent")

    def test_bad_json_keeps_output(self):
        r,v = self.pipeline([self.a],[ValueError("bad JSON")],"full")
        self.assertEqual(r.best_candidate.lean_code,self.a)
        self.assertIn("semantic_judging",r.semantic_evidence[0].issue)
        self.assertIsNone(r.semantic_label)

    def test_flip_updates_metadata(self):
        r,v = self.pipeline([self.a,self.b],[("Weaker","weak"),("Equivalent","ok")],use_checks=False)
        self.assertEqual(r.initial_candidate_id,"cand1")
        self.assertEqual(r.best_candidate.candidate_id,"cand2")
        self.assertEqual(r.backtranslation,"second")
        self.assertEqual(r.semantic_label,"Equivalent")

    def test_incomplete_pair(self):
        r,v = self.pipeline([self.a,self.b],[ValueError("malformed"),("Equivalent","ok")],use_checks=False)
        self.assertEqual(r.best_candidate.candidate_id,"cand1")

    def test_no_resurrection(self):
        r,v = self.pipeline([self.b,self.a],[])
        self.assertEqual(r.eligible_count,1)
        self.assertEqual(r.best_candidate.lean_code,self.a)
        self.assertEqual(v.backtranslate.call_count,1)

    def test_empty_pool(self):
        r,v = self.pipeline([self.b],[])
        self.assertIsNone(r.best_candidate)
        v.backtranslate.assert_not_called()

    def test_stale_identifier(self):
        bad = code(1,"∀ x : ℕ, Odd n")
        self.assertTrue(self.lean.has_undeclared_identifiers(self.s,bad))

    def test_distinct_structure_survives(self):
        alternative = self.s.model_copy(update={"conclusion":"Odd (n + 2)"})
        alias = self.s.model_copy(update={"conclusion":"Odd x","variables":[self.s.variables[0].model_copy(update={"name":"x"})]})
        with patch.object(self.gen,"extract_multiple_structures",return_value=[alias,alternative]):
            codes = self.gen.generate("Every natural number is odd.",self.s,[],2,sampling_mode="full")
        self.assertEqual(len(codes),2)
        self.assertIn("Odd (n + 2)",codes[1])

    def test_real_domain_not_counted_as_natural(self):
        self.s.variables[0].type="Real"
        with patch.object(self.lean,"typecheck_candidate",return_value=CompletedProcess([],0,"","")):
            c = self.lean.validate_candidates(self.s,[code(1,"∀ n : ℝ, n > 0")])
        self.assertFalse(CounterexampleValidator().check_candidates(self.s,c)[0].tested)
