"""Exercise the paired report using synthetic records, without running Lean."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import step19_dev20 as bench


class PairedTest(unittest.TestCase):
    def test_changed_only_and_resume(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(bench,"NEW",Path(tmp)), \
                patch.object(bench,"OLD",Path(tmp)/"old"), \
                patch.object(bench.runner,"check",return_value={"status":"accepted"}) as check:
            records = Path(tmp)/"records"
            records.mkdir()
            cases = (bench.ROOT/"evaluation/datasets/development.jsonl").read_text().splitlines()
            for i,line in enumerate(cases):
                for mode in bench.MODES:
                    case = json.loads(line)
                    chosen = "after" if i == 0 and mode == "adaptive" else "before"
                    d = dict(initial_candidate_id="cand1", eligible_count=2,
                             candidates=[dict(candidate_id="cand1",lean_code="before")])
                    bench.runner.save(records/f"{i}_{mode}.json",
                        dict(**case, mode=mode, trial=1, method_s=1, details=d, code=chosen,
                             check={"status":"accepted"}))
            bench.paired()
            bench.paired()
            self.assertEqual(check.call_count,1)
            folder = Path(tmp)/"paired"
            labels = bench.table(folder/"review.csv")
            for r in labels:
                r["faithful"] = "yes" if r["candidate"]=="after" else "no"
            bench.runner.write_csv(folder/"review.csv",list(labels[0]),labels)
            bench.report()
            result = next(r for r in bench.table(folder/"comparison.csv") if r["mode"]=="adaptive")
            self.assertEqual(result["gains"],"1")
            self.assertEqual(result["losses"],"0")
            self.assertEqual(result["same_pool_base"],"0/20")


if __name__ == "__main__":
    unittest.main()
