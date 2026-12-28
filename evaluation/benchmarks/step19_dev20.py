"""Compare Step 19 with saved Step 18 results and the same-pool base ranking."""
import argparse
import csv
import json
import subprocess
import sys
from collections import Counter
from pathlib import Path

import run_comparison as runner

ROOT = Path(__file__).resolve().parents[2]
RESULTS = ROOT / "evaluation/results"
NEW = RESULTS / "dev20_step19"
OLD = RESULTS / "dev20_step18"
MODES = ["structured", "fast", "fast_no_cex", "adaptive", "full"]


def table(path):
    with path.open(newline="", encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


def paired():
    """Store base selections separately. Only recompile changed outputs."""
    records = NEW / "records"
    folder = NEW / "paired"
    dest = folder / "records"
    rows = [runner.read(p) for p in sorted(records.glob("*.json"))]
    dataset = [json.loads(line) for line in
               (ROOT/"evaluation/datasets/development.jsonl").read_text().splitlines() if line.strip()]
    if len(rows) != 100 or {(r["id"],r["mode"],r["trial"]) for r in rows} != {
        (case["id"],mode,1) for case in dataset for mode in MODES
    }:
        raise SystemExit("Incomplete Step 19 run. Resume with the run command.")
    dest.mkdir(exist_ok=True,parents=True)
    changes = []
    for row in rows:
        mode = row["mode"]
        name = row["id"]+"_"+mode
        runner.save(dest/(name+".json"), row)
        if mode == "structured":
            continue
        d = row["details"]
        old_id = d.get("initial_candidate_id")
        old_code = next((c["lean_code"] for c in d.get("candidates",[]) if c["candidate_id"]==old_id), None)
        if old_id and old_code is None:
            raise ValueError(f"Invalid pre-rank candidate in {name}")
        changed = row["code"] != old_code
        path = dest/(name+"_base.json")
        check = row["check"]
        if changed:
            if path.exists() and runner.read(path)["code"] == old_code:
                check = runner.read(path)["check"]
            else:
                check = runner.check(old_code,180)
        base = dict(row,mode=mode+"_base",code=old_code,check=check,method_s=None,
                    details={"error":d.get("error")})
        runner.save(path,base)
        changes.append(dict(id=row["id"],mode=mode,eligible=d.get("eligible_count",0),
            switched=changed,error=bool(d.get("error")),
            evidence_errors=sum(bool(e["issue"]) for e in d.get("semantic_evidence",[]))))
    runner.write_csv(folder/"selection.csv",list(changes[0]),changes)
    runner.summarize(folder)
    print("Review",folder/"review.csv")
    print("Base rows reuse the same generation. No separate base latency is measured.")
    for mode in MODES[1:]:
        cases = [c for c in changes if c["mode"]==mode]
        print(mode,"multiple eligible",sum(c["eligible"]>1 for c in cases),
              "switched",sum(c["switched"] for c in cases),
              "evidence issues",sum(c["evidence_errors"] for c in cases))


def report():
    folder = NEW/"paired"
    if not (folder/"review.csv").exists():
        raise SystemExit("Run the paired command first.")
    runner.summarize(folder)
    previous = OLD/"summary.csv"
    old = {r["mode"]:r for r in table(previous)} if previous.exists() else {}
    new = {r["mode"]:r for r in table(folder/"summary.csv")}
    trials = {(r["mode"],r["id"]):r for r in table(folder/"trials.csv")}

    def score(row):
        if not row or row["accepted_pending_review"]!="0":
            return "pending"
        return row["accepted_and_faithful"]+"/20"

    def good(row):
        if row["status"]!="accepted":
            return False
        return {"yes":True,"no":False}.get(row["faithful"])

    result = []
    for m in MODES:
        outcomes = Counter()
        for (mode,i), r in trials.items():
            if mode != m or m == "structured":
                continue
            base = trials[m+"_base",i]
            if r["key"] == base["key"]:
                continue
            before, after = good(base), good(r)
            outcomes["pending" if None in (before,after) else "gain" if after>before else
                     "loss" if before>after else "neutral"] += 1
        row = dict(mode=m,step18=score(old.get(m)),same_pool_base=score(new[m+"_base"]) if m!="structured" else "-",
                   step19=score(new[m]),median_method_s=new[m]["median_method_s"],
                   gains=outcomes["gain"],losses=outcomes["loss"],neutral=outcomes["neutral"],
                   pending_changes=outcomes["pending"])
        result.append(row)
        print(row)
    runner.write_csv(folder/"comparison.csv",list(result[0]),result)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("action",choices=["dry","run","paired","report"])
    action = parser.parse_args().action
    if action == "paired":
        return paired()
    if action == "report":
        return report()
    cmd = [sys.executable,"-u",str(Path(runner.__file__)), "--run",NEW.name,
           "--limit","20","--runs","1","--seed","17","--modes",*MODES]
    if action=="dry":
        cmd.append("--dry-run")
    subprocess.run(cmd,cwd=ROOT,check=True)


if __name__=="__main__":
    main()
