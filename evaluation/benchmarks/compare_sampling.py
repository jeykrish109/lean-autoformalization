"""Run sequentially against the local backend. No external dependencies."""
import argparse
from datetime import datetime
import json
from pathlib import Path
from statistics import median
from time import perf_counter
from urllib.request import Request, urlopen
from urllib.error import HTTPError

CASES = {
    "odd": "The product of two odd natural numbers is odd.",
    "nested": "For every natural number, there exists a natural number greater than it.",
    "double": "For every natural number n, there exist natural numbers m and k such that m is greater than n and k is greater than m.",
}
MODES = ["fast", "adaptive", "full"]


def run(case, mode, trial):
    body = {"theorem": CASES[case], "sampling_mode": mode}
    request = Request("http://127.0.0.1:8000/formalize", json.dumps(body).encode(),
                      {"Content-Type": "application/json"})
    row = {"case": case, "mode": mode, "trial": trial, "request": body}
    start = perf_counter()
    try:
        with urlopen(request, timeout=900) as response:
            data = json.load(response)
        row["response"] = data
        if data["sampling_decision"]["mode"] != mode:
            raise ValueError("Server returned a different mode")
        row["seconds"] = data["timings"]["total_ms"] / 1000
    except HTTPError as exc:
        row["error"] = f"{exc.code}: {exc.read().decode()[:500]}"
    except (OSError, ValueError, KeyError, TypeError) as exc:
        row["error"] = str(exc)
    row["wall_seconds"] = perf_counter() - start
    return row


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--runs", type=int, default=1)
    parser.add_argument("--case", choices=[*CASES, "all"], default="odd")
    args = parser.parse_args()
    if args.runs < 1:
        parser.error("--runs must be positive")
    cases = list(CASES) if args.case == "all" else [args.case]
    folder = Path(__file__).resolve().parents[1] / "results"
    folder.mkdir(exist_ok=True)
    path = folder / datetime.now().strftime("sampling_%Y%m%d_%H%M%S_%f.jsonl")
    print("Saving", path, flush=True)
    rows = []
    with path.open("x") as f:
        for i in range(args.runs):
            for j, case in enumerate(cases):
                shift = (i+j) % 3
                for mode in MODES[shift:] + MODES[:shift]:
                    print(i+1, case, mode, flush=True)
                    row = run(case,mode,i+1)
                    print(json.dumps(row,ensure_ascii=False),file=f,flush=True)
                    if "error" in row:
                        raise SystemExit(row["error"])
                    rows.append(row)
                    data = row["response"]
                    best = data.get("best_candidate") or {}
                    print(round(row["seconds"],3), "s | requested",
                          data["sampling_decision"]["requested_candidates"],
                          "| candidates",len(data["candidates"]),flush=True)
                    print(best.get("lean_code","No eligible candidate"),flush=True)
    for case in cases:
        for mode in MODES:
            selection = [r for r in rows if r["case"]==case and r["mode"]==mode]
            times = [r["seconds"] for r in selection]
            selected = sum(bool(r["response"].get("best_candidate")) for r in selection)
            print(case,mode,"median server seconds",round(median(times),3),
                  "selected",f"{selected}/{len(times)}")


if __name__ == "__main__":
    main()
