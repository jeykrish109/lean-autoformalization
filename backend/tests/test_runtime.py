import os
import subprocess
import sys
import unittest
from contextlib import nullcontext
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import Mock, patch

from fastapi.testclient import TestClient
from app.main import app
from app.services.inference import generate
from app.services.lean_process import execute
from app.services.lean_validator import LeanValidator
from app.services.pairs import compare


def pair():
    return ("a", "b", "theorem a : ∀ n : ℕ, n = n := by sorry",
            "theorem b : ∀ m : ℕ, m = m := by sorry")


class RuntimeTests(unittest.TestCase):
    def test_startup_once_and_paths(self):
        with patch("app.main.Formalizer") as ctor, TestClient(app) as client:
            for name in ("../x.lean", "/x.lean", "x/y.lean", "..\\x.lean", "-x.lean"):
                self.assertEqual(client.post("/verify", json={"filename": name, "code":"x"}).status_code, 422)
            self.assertEqual(client.post("/prove").status_code, 404)
            ctor.assert_called_once()

    def test_batch(self):
        engine = LeanValidator(Path("."))
        engine.typecheck_candidate = Mock(return_value=subprocess.CompletedProcess(
            [], 1, "tmp/Pairs.lean:4:2: error: mismatch\nEND_PAIR_CHECKS\n", ""))
        a, b = compare(engine, [pair(), pair()])
        engine.typecheck_candidate.assert_called_once()
        self.assertFalse(a.forward_proved)
        self.assertTrue(a.backward_proved)
        self.assertTrue(b.equivalent)

    def test_global_error(self):
        engine = LeanValidator(Path("."))
        for status in (1,124):
            engine.typecheck_candidate = Mock(return_value=subprocess.CompletedProcess([],status,"","failed"))
            self.assertEqual(compare(engine,[pair()])[0].relation, "unknown")

    @unittest.skipUnless(os.getenv("LIVE_LEAN"), "requires built Lake project")
    def test_live(self):
        root = Path(__file__).resolve().parents[2] / "lean-sandbox/projects"
        engine = LeanValidator(root)
        a,b,c,d = pair()
        bad = d.replace("m = m", "m = 0")
        first, second = compare(engine, [(a,b,c,bad), pair()])
        self.assertFalse(first.equivalent)
        self.assertTrue(second.equivalent)

    def test_timeout_cleanup(self):
        with TemporaryDirectory() as folder, patch.dict(os.environ, PATH=folder):
            lake = Path(folder)/"lake"
            lake.write_text("#!/bin/sh\nexec /bin/sleep 10\n")
            lake.chmod(0o755)
            self.assertEqual(execute("x", folder, "OK.lean", 0.1).returncode, 124)
            self.assertEqual(list(Path(folder).iterdir()), [lake])
            with self.assertRaises(ValueError):
                execute("x",folder,"../x.lean")

    def test_batch_cache(self):
        class Inputs(dict):
            input_ids = SimpleNamespace(shape=(2, 1))
            def to(self, device):
                return self
        tok = Mock(return_value=Inputs())
        tok.apply_chat_template.side_effect = lambda x, **kw: x
        tok.decode.side_effect = lambda x, **kw: x[0]
        model = SimpleNamespace(device="cpu", generate=Mock(return_value=[[0,"a"],[0,"b"]]))
        owner = SimpleNamespace(model=model, tokenizer=tok)
        with patch.dict(sys.modules, torch=SimpleNamespace(inference_mode=nullcontext)):
            self.assertEqual(generate(owner, ["a","b","a"], 8), ["a","b","a"])
            self.assertEqual(generate(owner, ["b"], 8), ["b"])
            model.generate.assert_called_once()
