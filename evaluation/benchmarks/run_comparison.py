"""Step 17. Sequential, resumable development comparison using one loaded Qwen."""
import argparse
import csv
from contextlib import nullcontext
from dataclasses import asdict
import hashlib
import json
from pathlib import Path
import random
import re
import shutil
import statistics
import subprocess
import sys
from tempfile import TemporaryDirectory
import time
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "backend"), str(ROOT)]
PROJECT = ROOT / "lean-sandbox/projects"
MODES = ("raw", "structured", "fast", "fast_no_cex", "adaptive", "full", "fewshot")
CORE = MODES[:6]
EXAMPLES = [
    ("Every integer plus one is greater than itself.",
     "∀ z : ℤ, z + 1 > z"),
    ("For every even natural number n, adding four to n gives an even number.",
     "∀ n : ℕ, Even n → Even (n + 4)"),
]


def digest(data):
    return hashlib.sha256(data).hexdigest()


def save(path, obj):
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=2), encoding="utf8")
    tmp.replace(path)


def read(path):
    return json.loads(path.read_text(encoding="utf8"))


def write_csv(path, fields, rows):
    with path.open("w", newline="", encoding="utf8") as f:
        out = csv.DictWriter(f, fieldnames=fields)
        out.writeheader()
        out.writerows(rows)


def normalize_import(code):
    """Only replace the leading import block. Keep proof, binders and body intact."""
    return re.sub(r"\A(?:[ \t]*import[ \t]+[\w.]+[ \t]*\r?\n)+",
                  "import Mathlib\n", code, count=1)


def check(code, timeout):
    if not code or not code.strip():
        return {"status": "no_output"}
    if not re.search(r"(?m)^\s*theorem\s+", code):
        return {"status": "no_theorem"}
    start = time.perf_counter()
    with TemporaryDirectory(dir=PROJECT, prefix="eval_") as folder:
        path = Path(folder) / "Output.lean"
        path.write_text(code, encoding="utf8")
        try:
            p = subprocess.run(["lake", "env", "lean", str(path.relative_to(PROJECT))],
                               cwd=PROJECT, capture_output=True, text=True, timeout=timeout)
            out = dict(status="accepted" if p.returncode == 0 else "failed",
                       returncode=p.returncode, stdout=p.stdout, stderr=p.stderr)
        except subprocess.TimeoutExpired:
            out = {"status": "timeout"}
    return dict(out, seconds=time.perf_counter()-start)


class Engines:
    def __init__(self):
        from app.services.formalizer import Formalizer
        from app.models.schemas import FormalizeRequest
        from evaluation.baselines.raw_qwen import RawQwenBaseline
        from evaluation.baselines.structured_qwen import StructuredQwenBaseline
        from transformers import set_seed
        self.seed = set_seed
        self.request = FormalizeRequest
        self.engine = Formalizer()
        self.engine.model.eval()
        args = (self.engine.tokenizer, self.engine.model)
        self.raw = RawQwenBaseline(*args)
        self.structured = StructuredQwenBaseline(*args)

        class FewShot(RawQwenBaseline):
            def build_messages(self, theorem):
                system, user = super().build_messages(theorem)
                messages = [system]
                for prompt, body in EXAMPLES:
                    messages.extend([
                        dict(role="user", content=prompt),
                        dict(role="assistant", content="import Mathlib\n\ntheorem generated : "
                             + body + " := by\n  sorry")])
                return messages + [user]
        self.fewshot = FewShot(*args)

    def generate(self, mode, text):
        if mode in ("raw", "structured", "fewshot"):
            res = getattr(self, mode).generate(text)
            return res.lean_code, asdict(res)
        sampling = "fast" if mode == "fast_no_cex" else mode
        request = self.request(theorem=text, sampling_mode=sampling)
        if getattr(request, "sampling_mode", None) != sampling:
            raise RuntimeError("Update FormalizeRequest to Step 12 before benchmarking")
        # Only this single-process benchmark is affected. The patch is scoped to one call.
        ctx = (patch.object(self.engine.counterexample_validator, "check_candidates",
                            return_value=[]) if mode == "fast_no_cex" else nullcontext())
        with ctx:
            res = self.engine.formalize(request)
        payload = res.model_dump(mode="json")
        if (payload.get("sampling_decision") or {}).get("mode") != sampling:
            raise RuntimeError("Sampling mode not confirmed in API response")
        if mode == "fast_no_cex" and payload.get("counterexample_checks"):
            raise RuntimeError("Ablation did not disable counterexample checks")
        return (res.best_candidate.lean_code if res.best_candidate else None), payload


def summarize(folder):
    rows = [read(p) for p in sorted((folder/"records").glob("*.json"))]
    labels, review = {}, folder/"review.csv"
    if review.exists():
        with review.open(encoding="utf-8-sig", newline="") as f:
            for r in csv.DictReader(f):
                label = r["faithful"].strip().lower()
                if label not in ("", "yes", "no", "uncertain"):
                    raise ValueError("Use yes, no, uncertain or blank in review.csv")
                labels[r["key"]] = (label, r["notes"])
    reviews, flat, pairs = {}, [], {}
    for r in rows:
        code = r["code"] or ""
        key = digest((r["id"]+"\n"+code).encode())[:20]
        label, notes = labels.get(key, ("",""))
        if code:
            reviews[key] = dict(key=key, theorem=r["theorem"], reference=r["reference"],
                                candidate=code, faithful=label, notes=notes)
        mode = r["mode"]
        data = r["details"]
        flat.append(dict(id=r["id"], category=r["category"], trial=r["trial"], mode=mode,
                         status=r["check"]["status"], method_s=r["method_s"],
                         recheck_s=r["check"].get("seconds",""), faithful=label, key=key,
                         requested=(data.get("sampling_decision") or {}).get("requested_candidates",""),
                         error=data.get("error") or ""))
        if mode in ("fast","fast_no_cex"):
            pairs.setdefault((r["id"], r["trial"]), {})[mode] = r
    if not rows:
        print("No completed records yet.")
        return
    shuffled = list(reviews.values())
    random.Random(17).shuffle(shuffled)
    write_csv(folder/"review.csv", ["key","theorem","reference","candidate","faithful","notes"], shuffled)
    write_csv(folder/"trials.csv", list(flat[0]), flat)
    summaries = []
    for mode in sorted({r["mode"] for r in flat}):
        subset = [r for r in flat if r["mode"] == mode]
        accepted = [r for r in subset if r["status"] == "accepted"]
        times = [r["method_s"] for r in subset if r["method_s"] is not None and not r["error"]]
        pending = sum(r["faithful"] not in ("yes","no") for r in accepted)
        good = sum(r["faithful"]=="yes" for r in accepted)
        result = dict(mode=mode, attempts=len(subset), accepted=len(accepted),
                      failed=sum(r["status"]=="failed" for r in subset),
                      timeout=sum(r["status"]=="timeout" for r in subset),
                      missing=sum(r["status"] in ("no_theorem","no_output") for r in subset),
                      errors=sum(r["status"]=="error" for r in subset),
                      median_method_s=round(statistics.median(times),3) if times else "",
                      accepted_pending_review=pending, accepted_and_faithful=good,
                      success_pct="" if pending else round(100*good/len(subset),2))
        summaries.append(result)
        print(mode, "accepted", f"{len(accepted)}/{len(subset)}", "median method s",
              result["median_method_s"], "pending accepted reviews",pending)
    write_csv(folder/"summary.csv", list(summaries[0]), summaries)
    comparison = []
    for (case,trial),pair in pairs.items():
        if len(pair)!=2:
            continue
        a,b = pair["fast"],pair["fast_no_cex"]
        def pool(r):
            return sorted(c["lean_code"] for c in r["details"].get("candidates",[]))
        same = bool(pool(a)) and pool(a)==pool(b)
        comparison.append(dict(id=case, trial=trial, same_nonempty_pool=same,
                               selection_changed=a["code"]!=b["code"],
                               disagreements=sum(c["tested"] and not c["passed"]
                                                 for c in a["details"].get("counterexample_checks",[]))))
    write_csv(folder/"ablation.csv",["id","trial","same_nonempty_pool","selection_changed","disagreements"],comparison)


def main(argv=None, *, dataset_name="development", modes=MODES):
    p = argparse.ArgumentParser()
    p.add_argument("--run", default="pilot")
    p.add_argument("--limit", type=int, default=1)
    p.add_argument("--runs", type=int, default=1)
    p.add_argument("--seed", type=int, default=17)
    p.add_argument("--timeout",type=int,default=180)
    p.add_argument("--modes",nargs="+",choices=modes,default=list(CORE))
    p.add_argument("--normalize-raw",action="store_true")
    p.add_argument("--summarize",action="store_true")
    p.add_argument("--dry-run",action="store_true")
    args = p.parse_args(argv)
    if not re.fullmatch(r"[A-Za-z0-9_-]+",args.run):
        p.error("Choose a simple run name")
    folder = ROOT / "evaluation/results" / args.run
    if args.summarize:
        summarize(folder)
        return
    dataset = ROOT / "evaluation/datasets" / f"{dataset_name}.jsonl"
    cases = [json.loads(line) for line in dataset.read_text(encoding="utf8").splitlines() if line.strip()]
    if not 1 <= args.limit <= len(cases) or min(args.runs,args.timeout)<1:
        p.error("Invalid limit, timeout or run count")
    if len(set(args.modes))!=len(args.modes) or args.normalize_raw and "raw" not in args.modes:
        p.error("Use unique modes. Normalization requires raw.")
    config = vars(args).copy()
    config["files"] = {}
    for subdir in ("backend/app", "evaluation/baselines"):
        for path in sorted((ROOT/subdir).rglob("*.py")):
            config["files"][str(path.relative_to(ROOT))]=digest(path.read_bytes())
    for path in (Path(__file__), dataset, PROJECT/"lean-toolchain", PROJECT/"lake-manifest.json"):
        if path.exists():
            config["files"][str(path.relative_to(ROOT))]=digest(path.read_bytes())
    jobs=[]
    for trial in range(args.runs):
        for i,case in enumerate(cases[:args.limit]):
            offset = (i+trial) % len(args.modes)
            for mode in args.modes[offset:]+args.modes[:offset]:
                jobs.append((case,trial+1,mode,args.seed+trial*len(cases)+i))
    print(len(jobs),"generation requests;",folder,flush=True)
    if args.dry_run:
        return
    if not shutil.which("lake") or not PROJECT.is_dir():
        p.error("Run inside the original project with Lake installed.")
    records = folder/"records"
    records.mkdir(parents=True,exist_ok=True)
    manifest=folder/"manifest.json"
    if manifest.exists() and read(manifest)!=config:
        p.error("Code, data or settings changed. Use a fresh --run name.")
    save(manifest,config)
    engines=None
    try:
        for case,trial,mode,seed in jobs:
            base = f"{case['id']}_{trial}_"
            target = records/(base+mode+".json")
            if not target.exists():
                if engines is None:
                    engines=Engines()
                print(base+mode,flush=True)
                engines.seed(seed)
                start=time.perf_counter()
                try:
                    code,details=engines.generate(mode,case["theorem"])
                    elapsed=round(time.perf_counter()-start,6)
                    verification=check(code,args.timeout)
                    if details.get("error"):
                        verification={"status":"error"}
                except Exception as exc:
                    code,details,elapsed,verification=None,{"error":repr(exc)},None,{"status":"error"}
                    print("ERROR",repr(exc),flush=True)
                save(target,dict(**case,trial=trial,mode=mode,seed=seed,code=code,details=details,
                                 method_s=elapsed,check=verification))
                print(verification["status"],elapsed,flush=True)
            if mode=="raw" and args.normalize_raw:
                dest=records/(base+"raw_import.json")
                if not dest.exists():
                    row=read(target)
                    code=normalize_import(row["code"] or "")
                    if code!= (row["code"] or ""):
                        row["check"]=check(code,args.timeout)
                    row.update(mode="raw_import",code=code,method_s=None)
                    save(dest,row)
    finally:
        summarize(folder)


if __name__ == "__main__":
    main()
