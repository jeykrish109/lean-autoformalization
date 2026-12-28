"""Replay fixed Lean inputs with/without grouping. No model inference."""
import argparse
import json
from pathlib import Path
import sys
from time import perf_counter
from tempfile import TemporaryDirectory
from statistics import median

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))
from app.services.candidate_dedup import group_candidates
from app.services.counterexample_validator import CounterexampleValidator
from app.services.lean_validator import LeanValidator
from app.services.ranking import CandidateRanker
from app.models.schemas import StructuredTheorem

fixture = json.loads(Path(__file__).with_name("odd_product.json").read_text())
codes = fixture["codes"]
s = StructuredTheorem.model_validate(fixture["structured"])


class CountingValidator(LeanValidator):

    def __init__(self, workspace_dir, output_dir):
        super().__init__(workspace_dir)
        self.output_dir = output_dir
        self.calls = 0

    def typecheck_candidate(self, filename, code):
        self.calls += 1

        relative_path = self.output_dir / filename

        return super().typecheck_candidate(
            str(relative_path),
            code,
        )


def replay(enabled):
    project = ROOT / "lean-sandbox" / "projects"
    with TemporaryDirectory(dir=project) as folder:
        validator = CountingValidator(
            workspace_dir=project,
            output_dir=Path(folder).relative_to(project),
        )
        start = perf_counter()
        inputs, groups = (group_candidates(codes) if enabled else
                          (codes, [[i+1] for i in range(len(codes))]))
        checked = validator.validate_candidates(s, inputs)
        pairs = validator.check_equivalence_pairs(checked)
        clusters = validator.build_equivalence_clusters(checked, pairs)
        checked = validator.attach_cluster_metadata(
            checked, validator.build_cluster_lookup(clusters))
        checks = CounterexampleValidator().check_candidates(s, checked)
        ranker = CandidateRanker()
        ranked = ranker.rerank_candidates(checked, checks)
        best = ranker.select_best(ranked)
        elapsed = perf_counter() - start
        if not all(c.compiles for c in checked):
            raise RuntimeError([(c.stdout, c.stderr) for c in checked if not c.compiles])
        rejected = sorted(i for r in checks if r.tested and not r.passed
                          for i in groups[int(r.candidate_id[4:])-1])
        passed = sorted(i for r in checks if r.tested and r.passed
                        for i in groups[int(r.candidate_id[4:])-1])
        if not best or best.lean_code not in codes[:2] or rejected != [3,4] or passed != [1,2]:
            raise RuntimeError("Unexpected selection or bounded results")
        return dict(dedup=enabled, seconds=round(elapsed, 4), calls=validator.calls,
                    groups=groups, pairs=len(pairs), best=best.candidate_id,
                    rejected_sources=rejected)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--runs", type=int, default=0, help="paired Lean trials, default dry run")
    args = parser.parse_args()
    print("Groups:", group_candidates(codes)[1], flush=True)
    rows = []
    for i in range(args.runs):
        for enabled in ((True, False) if i % 2 else (False, True)):
            row = replay(enabled)
            rows.append(row)
            print(json.dumps(row), flush=True)
    if rows:
        for mode in [False, True]:
            print("dedup", mode, "median seconds",
                  median(r["seconds"] for r in rows if r["dedup"] == mode))
