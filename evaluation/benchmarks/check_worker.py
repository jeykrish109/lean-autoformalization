"""Live smoke test. Run from the repository root. No Qwen needed."""
from pathlib import Path
import os
import sys
import time

root = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(root/"backend"))
from app.services import lean_worker as w
from app.services.batch_compiler import BatchCompiler

project = root/"lean-sandbox/projects"
os.environ["LEAN_PERSISTENT"] = "1"


def code(n, prop):
    return f"import Mathlib\n\ntheorem cand{n} : {prop} := by\n  sorry"


def run(label, props, expected):
    start = time.monotonic()
    results = BatchCompiler().compile_candidates(
        [code(i,p) for i,p in enumerate(props,1)],project)
    codes = [results[i].returncode for i in range(1,len(props)+1)]
    print(label, codes, round(time.monotonic()-start,3),"seconds",flush=True)
    if w.DISABLED or w.SERVER is None or codes != expected:
        raise SystemExit("Worker check failed. Keep LEAN_PERSISTENT unset. " + str(results)[:500])
    return w.SERVER.version


good = "∀ x : ℤ, x = x"
other = "∀ y : ℝ, y + 0 = y"
run("cold",[good],[0])
run("mixed",[good,"∀ x : ℤ, MissingPredicate x"],[0,1])
version = run("warm",[other],[0])
if run("cached",[other],[0]) != version:
    raise SystemExit("Cache miss")
print("Worker passed")
