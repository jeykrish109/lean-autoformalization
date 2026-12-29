"""Check dataset structure and Lean elaboration without proving the propositions."""
import argparse
from collections import Counter
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[2]

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--data-only", action="store_true")
    args = parser.parse_args()
    seen = set()
    lines = ["import Mathlib", "set_option autoImplicit false", "namespace ReferenceChecks"]
    for split, size in (("development",20),("heldout",50)):
        path = ROOT / "evaluation" / "datasets" / (split + ".jsonl")
        rows = [json.loads(line) for line in path.read_text(encoding="utf8").splitlines()]
        counts = Counter(r["category"] for r in rows)
        if len(rows)!=size or len(counts)!=10 or (split=="heldout" and set(counts.values())!={5}):
            raise ValueError(f"Unexpected distribution: {counts}")
        for i,r in enumerate(rows,1):
            if r["id"] != f"{split}_{i:02}" or type(r["expected_truth"]) is not bool:
                raise ValueError(r["id"])
            for field in ("theorem","reference"):
                value = " ".join(r[field].split())
                if not value or (field,value) in seen or "\n" in r[field]:
                    raise ValueError((r["id"],field))
                seen.add((field,value))
            lines.append(f"def {r['id']} : Prop := {r['reference']}")
        print(f"{split}: {size} rows, {len(counts)} categories", flush=True)
    lines.append("end ReferenceChecks")
    if args.data_only:
        return
    project = ROOT / "lean-sandbox" / "projects"
    with TemporaryDirectory(dir=project,prefix="refs_") as d:
        source = Path(d) / "References.lean"
        source.write_text("\n".join(lines)+"\n", encoding="utf8")
        print("Checking 70 Lean propositions. Line 4 is development_01, line 24 is heldout_01.",flush=True)
        subprocess.run(["lake","env","lean",str(source.relative_to(project))],cwd=project,timeout=300,check=True)
    print("All 70 reference propositions elaborated.")
if __name__=="__main__":
    main()
