"""Run only hybrid. Reuse the comparison runner's checkpoints and review workflow."""
import argparse

import run_comparison as runner


def audit(folder):
    rows = []
    for path in sorted((folder / "records").glob("*_hybrid.json")):
        record = runner.read(path)
        data = record["details"]
        best = (data.get("best_candidate") or {}).get("candidate_id")
        origins = data.get("candidate_origins") or {}
        direct = next((c for c in data.get("candidates", [])
                       if "fewshot" in origins.get(c["candidate_id"], [])), {})
        reasons = direct.get("rejection_reasons", [])
        rows.append(dict(
            id=record["id"], trial=record["trial"], status=record["check"]["status"],
            selected="+".join(origins.get(best, [])),
            direct_id=direct.get("candidate_id", ""),
            direct_compiles=direct.get("compiles", ""),
            direct_selected=bool(best and direct.get("candidate_id") == best),
            issue=data.get("error") or data.get("direct_issue") or " | ".join(reasons),
            direct_warnings=" | ".join(direct.get("soft_warnings", [])),
            selected_warnings=" | ".join((data.get("best_candidate") or {}).get("soft_warnings", [])),
            direct_score=direct.get("score", ""),
            eligible=data.get("eligible_count", ""),
        ))
    if rows:
        runner.write_csv(folder / "hybrid_audit.csv", list(rows[0]), rows)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("split", choices=["pilot", "development", "heldout", "fresh"])
    parser.add_argument("--run")
    action = parser.add_mutually_exclusive_group()
    action.add_argument("--dry-run", action="store_true")
    action.add_argument("--summarize", action="store_true")
    args = parser.parse_args()
    dataset = "development" if args.split == "pilot" else args.split
    count = {"pilot": 1, "development": 20, "heldout": 50, "fresh": 8}[args.split]
    name = args.run or "hybrid_" + args.split
    if not name.startswith("hybrid_"):
        parser.error("Use a new name starting with hybrid_")
    argv = ["--run", name, "--modes", "hybrid", "--limit", str(count)]
    if args.dry_run:
        argv.append("--dry-run")
    if args.summarize:
        argv.append("--summarize")
    runner.main(argv, dataset_name=dataset, modes=("hybrid",))
    if not args.dry_run:
        audit(runner.ROOT / "evaluation/results" / name)


if __name__ == "__main__":
    main()
