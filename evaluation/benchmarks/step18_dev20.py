"""Run or compare the frozen dev20 development protocol, never the held-out split."""
import argparse
import csv
import subprocess
import sys
from pathlib import Path

root = Path(__file__).resolve().parents[2]
runner = root / "evaluation/benchmarks/run_comparison.py"
results = root / "evaluation/results"
run = "dev20_step18"
modes = "raw fewshot structured fast fast_no_cex adaptive full".split()


def main():
    p = argparse.ArgumentParser()
    p.add_argument("action", choices=["dry","run","report"])
    action = p.parse_args().action
    cmd = [sys.executable, "-u", str(runner), "--run", run]
    if action != "report":
        cmd += ["--limit","20","--runs","1","--seed","17","--modes",*modes,"--normalize-raw"]
        if action == "dry":
            cmd.append("--dry-run")
        subprocess.run(cmd,cwd=root,check=True)
        return
    if not (results/run/"review.csv").exists():
        p.error("Finish the new run first.")
    subprocess.run(cmd+["--summarize"],cwd=root,check=True)
    tables = []
    for folder in ["dev20",run]:
        with (results/folder/"summary.csv").open(newline="") as f:
            table = {r["mode"]:r for r in csv.DictReader(f)}
        if set(table) != set(modes+["raw_import"]) or any(r["attempts"]!="20" for r in table.values()):
            p.error(f"Incomplete summary in {folder}")
        tables.append(table)
    print("mode | accepted before/after | faithful+accepted before/after | median method seconds before/after")
    for mode in modes+["raw_import"]:
        old,new = [table[mode] for table in tables]
        def score(row):
            return row["accepted_and_faithful"] if row["accepted_pending_review"]=="0" else "pending"
        print(mode, old["accepted"]+"/"+new["accepted"], score(old)+"/"+score(new),
              (old["median_method_s"] or "-")+"/"+(new["median_method_s"] or "-"), sep=" | ")


if __name__ == "__main__":
    main()
