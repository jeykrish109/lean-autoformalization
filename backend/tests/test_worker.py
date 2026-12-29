import queue
import subprocess
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from app.services import lean_worker as w
from app.services.batch_compiler import BatchCompiler
from app.services.counterexample_validator import CounterexampleValidator, VarTerm
from app.services.lean_validator import LeanValidator


def code(n):
    return f"import Mathlib\n\ntheorem cand{n} : ∀ x : ℤ, x = x := by\n  sorry"


class WorkerTests(unittest.TestCase):
    def test_mixed(self):
        compiler = BatchCompiler()
        output = ("VerificationBatch.lean:3:8: warning: declaration uses `sorry`\n"
                  "VerificationBatch.lean:6:22: error(lean.unknownIdentifier): unknown\n")
        with patch.object(compiler, "execute_source",
                          return_value=subprocess.CompletedProcess([],1,output,"")) as call:
            results = compiler.compile_candidates([code(1),code(2)],Path("."))
            self.assertEqual(call.call_count,1)
            self.assertEqual([results[i].returncode for i in (1,2)],[0,1])

    def test_truncated(self):
        c = BatchCompiler()
        batch = c.build_batch([c.parse_candidate(i,code(i)) for i in (1,2)])
        r = subprocess.CompletedProcess([],1,"X.lean:3:1: error: failed","")
        self.assertEqual(c.reconstruct_results(batch,r,"X.lean").fallback_indices,{2})
        r.stdout = "X.lean:1:0: error: imports"
        self.assertEqual(c.reconstruct_results(batch,r,"X.lean").fallback_indices,{1,2})

    def test_cache(self):
        with TemporaryDirectory() as root, patch.dict(w.os.environ,LEAN_PERSISTENT="0"), \
             patch.object(w,"execute") as run:
            run.return_value = subprocess.CompletedProcess([],0,"","")
            for _ in range(2):
                w.compile_source(code(1),root,"X.lean",120)
            self.assertEqual(run.call_count,1)
            (Path(root)/"lean-toolchain").write_text("changed")
            run.return_value = subprocess.CompletedProcess([],124,"","")
            for _ in range(2):
                w.compile_source(code(1),root,"X.lean",120)
            self.assertEqual(run.call_count,3)

    def test_version(self):
        server = object.__new__(w.Server)
        server.uri = "test"
        server.inbox = queue.Queue()
        for v in (2,1):
            server.inbox.put(dict(method="textDocument/publishDiagnostics",
                                  params=dict(uri="test",version=v,diagnostics=[v])))
        server.inbox.put(dict(id=2,result=None))
        self.assertEqual(server.wait(2,w.time.monotonic()+1),[2])

    def test_unicode(self):
        v = LeanValidator(Path("."))
        self.assertFalse(v._proposition_has_free_identifiers("∀ n₁ : ℕ, ∃ n₂ : ℕ, Odd (n₁ + n₂)"))
        self.assertTrue(v._proposition_has_free_identifiers("∀ n₁ : ℕ, Odd n₂"))

    def test_unbound(self):
        with self.assertRaisesRegex(ValueError,"Unbound"):
            CounterexampleValidator().eval_term(VarTerm("a"),{})

    def test_timeout_verdict(self):
        from app.models.schemas import StructuredTheorem
        from app.services.counterexample_validator import CounterexampleValidator
        validator = LeanValidator(Path("."))
        structure = StructuredTheorem(domain="integers", variables=[], hypotheses=[],
                                      quantifiers=[], conclusion="True")
        with patch.object(validator, "typecheck_candidate", return_value=subprocess.CompletedProcess(
                [], 124, "", "Lean worker timeout")):
            candidates = validator.validate_candidates(structure, [code(1)])
        c = validator.attach_cluster_metadata(candidates, {})[0]
        self.assertTrue(c.timed_out)
        self.assertFalse(c.compiles)
        self.assertNotIn("failed", str(c.rejection_reasons))
        check = CounterexampleValidator().check_candidates(structure, [c])[0]
        self.assertIn("timed out", check.reason)

    def test_warmup_budget(self):
        with patch.dict(w.os.environ, LEAN_PERSISTENT="1", LEAN_STARTUP_TIMEOUT="300"), \
             patch.object(w, "SERVER", object()), patch.object(w, "DISABLED", False), \
             patch.object(w, "compile_source") as run:
            run.return_value = subprocess.CompletedProcess([],0,"","")
            w.warmup(Path("."))
            self.assertEqual(run.call_args.args[-1],300)
            run.return_value = subprocess.CompletedProcess([],124,"","timeout")
            with self.assertRaises(RuntimeError):
                w.warmup(Path("."))
