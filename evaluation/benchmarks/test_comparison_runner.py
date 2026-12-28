"""Offline tests for Step 17. No model or compiler required."""
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
import csv
from unittest.mock import patch
import unittest

import run_comparison as runner


class FakeEngine:
    def seed(self, seed):
        pass

    def generate(self, mode, text):
        code="import data.nat\ntheorem generated : True := by sorry"
        return code, {"candidates":[{"lean_code":code}]}


class RunnerTests(unittest.TestCase):
    def test_import_only(self):
        code = "import data.nat\nimport data.int\n\ntheorem generated : True := by sorry"
        self.assertEqual(runner.normalize_import(code), "import Mathlib\n\ntheorem generated : True := by sorry")
        self.assertEqual(runner.normalize_import("bad"),"bad")

    def test_non_output(self):
        self.assertEqual(runner.check(None, 30)["status"],"no_output")
        self.assertEqual(runner.check("import Mathlib", 30)["status"],"no_theorem")

    def test_resume_and_review(self):
        with TemporaryDirectory() as temp:
            root=Path(temp)
            dataset=root/"evaluation/datasets/development.jsonl"
            dataset.parent.mkdir(parents=True)
            dataset.write_text('{"id":"development_01","theorem":"test","reference":"True","category":"test"}')
            with patch.object(runner,"ROOT",root), patch.object(runner,"__file__",str(dataset)), \
                 patch.object(runner,"PROJECT",root), patch.object(runner.shutil,"which",return_value="lake"), \
                 patch.object(runner,"Engines",FakeEngine),patch.object(runner,"check",return_value={"status":"accepted"}) as check, \
                 patch.object(sys,"argv",["runner","--normalize-raw","--modes",*runner.MODES]):
                runner.main()
                self.assertEqual(check.call_count,8)
                folder=root/"evaluation/results/pilot"
                review=folder/"review.csv"
                with review.open() as f:
                    rows=list(csv.DictReader(f))
                self.assertEqual(len(rows),2)
                for r in rows:
                    r["faithful"]="yes"
                runner.write_csv(review,list(rows[0]),rows)
                runner.main()
                self.assertEqual(check.call_count,8)
                with (folder/"summary.csv").open() as f:
                    self.assertEqual([r["success_pct"] for r in csv.DictReader(f)],["100.0"]*8)
                self.assertIn("True,False", (folder/"ablation.csv").read_text())


if __name__=="__main__":
    unittest.main()
