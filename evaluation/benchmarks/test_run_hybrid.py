import csv
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

import run_hybrid as hybrid


class HybridRunner(TestCase):
    def test_pilot_resume_and_audit(self):
        r = hybrid.runner
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            cases = root / "evaluation/datasets/development.jsonl"
            cases.parent.mkdir(parents=True)
            cases.write_text('{"id":"dev1","category":"test","theorem":"input","reference":"True"}')
            folder = root / "evaluation/results/hybrid_pilot"
            with patch.object(r, "ROOT", root), patch.object(r, "__file__", str(cases)), \
                 patch.object(r, "PROJECT", root), patch.object(r.shutil, "which", return_value="lake"), \
                 patch.object(r, "Engines") as engines, patch("sys.argv", ["runner", "pilot"]):
                engine = engines.return_value
                engine.generate.return_value = (None, {
                    "candidate_origins": {"cand1": ["fewshot"]},
                    "candidates": [{"candidate_id": "cand1", "compiles": True,
                                    "rejection_reasons": ["domain mismatch"]}],
                })
                hybrid.main()
                hybrid.main()
                engine.generate.assert_called_once_with("hybrid", "input")
                with (folder / "hybrid_audit.csv").open() as f:
                    row, = csv.DictReader(f)
                self.assertEqual(row["issue"], "domain mismatch")
                self.assertEqual(row["direct_selected"], "False")
                self.assertEqual(row["status"], "no_output")
