# Lean Proof Platform

Translate English mathematical statements into Lean 4 and evaluate how the system
chooses between different candidate formalizations. The platform uses Qwen2.5-1.5B-Instruct,
PyTorch, FastAPI, Next.js and Mathlib. It runs locally.

**Scope:** Generated statements use `by sorry`. Lean checks that the declarations
elaborate. The proof remains open. A faithful translation of a false claim should
still express that false claim.

## Example

Input: “The product of two odd natural numbers is odd.”

```lean
import Mathlib.Algebra.Ring.Parity

theorem cand2 : ∀ (m : ℕ) (n : ℕ), Odd m → Odd n → Odd (m * n) := by
  sorry
```

A candidate missing the second oddness premise disagrees with this statement at
`m = 1, n = 0`. The bounded evaluator can expose that difference for supported
natural-number expressions. Its reference comes from model extraction and can
itself be wrong.

## Run locally

Use a trusted local environment. Lean source can execute commands. The temporary
directories, filename validation and timeouts do not provide a security sandbox.
Keep the server on loopback and review external Lean code before running it.

Use Python 3.13, Node.js with npm, and elan with Lake. The project toolchain and
Mathlib revision are specified under `lean-sandbox/projects`. With the repository
root as the working directory:

```bash
python3 -m venv backend/.venv
source backend/.venv/bin/activate
python -m pip install -r backend/requirements.txt
(cd lean-sandbox/projects && lake exe cache get && lake build)
(cd frontend && npm ci)
(cd backend && python -m uvicorn app.main:app --host 127.0.0.1 --port 8000)
```

The server loads Qwen once per worker. Initial setup downloads the model and
Lean dependencies. In a second terminal at the repository root:

```bash
cd frontend
npm run dev
```

Open [Lean Studio](http://localhost:3000) and choose **Hybrid** for the two-source
pipeline. Inspect the proposed Lean statement, alternatives, syntax tree, compiler
diagnostics, semantic evidence and timings. The interface also supports saved
examples. [API docs](http://127.0.0.1:8000/docs) are available after startup.

```bash
curl -s http://127.0.0.1:8000/formalize \
  -H 'Content-Type: application/json' \
  -d '{"theorem":"The product of two odd natural numbers is odd.","sampling_mode":"hybrid"}'
```

## How selection works

1. Qwen extracts typed variables, hypotheses and a conclusion. Deterministic
   normalization and beam search produce Lean statements. Fast skips additional
   structure sampling, adaptive varies the budget, and full requests extra samples.
2. Hybrid combines the fast path with one direct few-shot Lean completion.
   Supported expressions are deduplicated using scoped syntax trees.
3. Lean checks candidates grouped by imports. Bounded testing compares supported
   formulas. Pairwise Lean implication attempts provide evidence for clustering.
   A failed tactic is inconclusive.
4. Hybrid treats disagreements with the extracted domain and bounded reference
   as soft warnings. Compiler and safety failures still disqualify candidates.
   Up to three candidates receive backtranslation, schema comparison and an
   English-language model judgment. These signals are heuristic.

## Evaluation

Historical local runs used one trial per statement. A held-out input counts as a
success when its selected declaration elaborates and an AI-assisted review judges
it faithful to the English and its reference. Equivalent rewrites count. The
50 inputs informed later design decisions, so the comparison is exploratory.

| Method | Elaborated / 50 | Faithful / 50 |
|---|---:|---:|
| Direct Qwen | 0 | 0 |
| Direct with import normalization | 1 | 0 |
| Few-shot | 33 | 27 |
| Structured | 18 | 10 |
| Fast | 18 | 10 |
| Fast without counterexamples | 18 | 10 |
| Adaptive | 19 | 11 |
| Full | 19 | 11 |
| Hybrid with soft ranking | 37 | 29 |
| Hybrid + persistent worker | 38 | 30 |

### Runtime comparison

| Held-out pipeline | Timed rows | Median | Mean | P95 |
|---|---:|---:|---:|---:|
| Previous hybrid | 49 | 224.65 s | 201.71 s | 337.72 s |
| Optimized hybrid | 50 | 20.93 s | 32.68 s | 127.84 s |

One earlier exception had no timing. P95 uses linear interpolation. Times include
cold starts and no-output cases. On the 49 common timed inputs, median method time
fell from 224.65 s to 20.72 s. Including separate CLI rechecks, paired-input
medians were 269.32 s and 95.65 s. The runtime changes were evaluated together
on a local Apple Silicon machine with one trial. These data cannot isolate a
worker-only effect. The independent CLI rechecks consumed 2,517 s across the
optimized run, compared with 1,634 s for the method itself.

The optimized pipeline produced 30 faithful statements, 8 elaborated statements
with changed meaning and 12 missing outputs. The previous pipeline achieved 29
faithful statements, 8 with changed meaning, 12 missing outputs and one error.
The only gain in faithfulness was heldout_01, where the correct integer candidate
previously timed out. On the eight additional smoke tests, acceptance rose
from 6 to 7 but faithfulness stayed at 6. The additional output changed a universal
binder to an existential. Median method time fell from 188.18 s to 27.82 s.

The review assesses translation, not theorem truth. Equivalent predicate rewrites,
vacuous binders over inhabited types and duplicate premises were accepted.
No independent human adjudication was performed. The small differences between
methods need confirmation on unseen inputs.

## Tests and benchmarks

Run from the root with the backend environment active.

```bash
(cd backend && python -m unittest discover -s tests)
python -m unittest discover -s evaluation/benchmarks
(cd frontend && node --experimental-strip-types --test tests/lean-studio.mjs)
(cd backend && LIVE_LEAN=1 python -m unittest discover -s tests -p test_runtime.py)
python evaluation/benchmarks/run_hybrid.py pilot --run hybrid_local_pilot --dry-run
python -u evaluation/benchmarks/run_hybrid.py pilot --run hybrid_local_pilot
```

The benchmark loads its own model. Use a new run name after changing code.
See [hybrid evaluation](evaluation/benchmarks/HYBRID.md), [runtime notes](RUNTIME.md)
and [worker checks](docs/lean-worker.md).
