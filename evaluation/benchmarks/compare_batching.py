import json
import sys

from pathlib import Path
from statistics import median
from time import perf_counter

ROOT = Path(__file__).resolve().parents[2]

sys.path.insert(0, str(ROOT / "backend"))

from app.services.lean_validator import LeanValidator
from app.models.schemas import StructuredTheorem


workspace = ROOT / "lean-sandbox" / "projects"

structured = StructuredTheorem(
    domain="natural numbers",
    variables=[
        {"name": "m", "type": "Nat"},
        {"name": "n", "type": "Nat"},
    ],
    quantifiers=["forall"],
    hypotheses=[
        {"name": "h1", "statement": "Odd m"},
        {"name": "h2", "statement": "Odd n"},
    ],
    conclusion="Odd (m * n)",
)


def build_candidates(count):
    candidates = []

    for i in range(count):
        proposition = (
            "∀ m n : ℕ, Odd m → Odd n → Odd (m * n)"
            if i % 2 == 0
            else "∀ m n : ℕ, Odd m → Odd (m * n)"
        )

        code = (
            "import Mathlib.Algebra.Ring.Parity\n\n"
            f"theorem cand{i + 1} : {proposition} := by\n"
            "  sorry"
        )

        candidates.append(code)

    return candidates


def run_trial(candidates, batching):

    validator = LeanValidator(
        workspace,
        use_batching=batching,
    )

    if batching:
        assert validator.can_batch_candidates(candidates)

    start = perf_counter()

    results = validator.validate_candidates(
        structured,
        candidates,
    )

    elapsed = perf_counter() - start

    assert len(results) == len(candidates)
    assert all(candidate.compiles for candidate in results)
    assert all(candidate.domain_matches_expected for candidate in results)

    return {
        "batching": batching,
        "candidate_count": len(candidates),
        "elapsed_seconds": round(elapsed, 4),
        "scores": {
            candidate.candidate_id: candidate.score
            for candidate in results
        },
    }


def benchmark(counts, runs):

    records = []

    for count in counts:

        candidates = build_candidates(count)

        sequential_times = []
        batched_times = []

        for trial in range(runs):

            order = (
                [False, True]
                if trial % 2 == 0
                else [True, False]
            )

            paired_results = {}

            for batching in order:

                result = run_trial(candidates, batching)

                result["trial"] = trial + 1

                records.append(result)
                paired_results[batching] = result

                elapsed = result["elapsed_seconds"]

                if batching:
                    batched_times.append(elapsed)
                else:
                    sequential_times.append(elapsed)

                print(
                    f"Candidates: {count} | "
                    f"Trial: {trial + 1} | "
                    f"Batching: {batching} | "
                    f"Time: {elapsed:.3f}s",
                    flush=True,
                )

            assert (
                paired_results[False]["scores"]
                == paired_results[True]["scores"]
            )

        sequential_median = median(sequential_times)
        batched_median = median(batched_times)

        speedup = sequential_median / batched_median

        print(f"\nCandidate count: {count}")
        print(f"Sequential median: {sequential_median:.3f}s")
        print(f"Batched median: {batched_median:.3f}s")
        print(f"Speedup: {speedup:.2f}x\n")

    return records


if __name__ == "__main__":

    results = benchmark(
        counts=[2, 4, 8],
        runs=2,
    )

    output_dir = ROOT / "evaluation" / "results"
    output_dir.mkdir(parents=True, exist_ok=True)

    output_path = output_dir / "batching_benchmark.json"

    output_path.write_text(
        json.dumps(results, indent=2),
        encoding="utf-8",
    )

    print(f"Results saved to {output_path}")