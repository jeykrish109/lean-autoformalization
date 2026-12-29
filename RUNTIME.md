# Local runtime changes

Use Python 3.13 and a separate virtual environment to try the pinned direct dependencies.
Keep your working environment until the new one passes. The server loads Qwen once per
worker during startup. Run one worker on a single GPU. The API accepts trusted local
inputs only. Lean can execute commands. Temporary files and timeouts do not isolate
untrusted code from the host.

```bash
python3 -m venv ~/.lean-runtime-env
source ~/.lean-runtime-env/bin/activate
python -m pip install -r backend/requirements.txt
(cd backend && python -m unittest discover -s tests)
python -m unittest discover -s evaluation/benchmarks
(cd backend && LIVE_LEAN=1 python -m unittest discover -s tests -p test_runtime.py)
python evaluation/benchmarks/calibrate_schema.py
python -u evaluation/benchmarks/run_hybrid.py fresh
```

Start the API separately from backend with `python -m uvicorn app.main:app --port 8000`.
POST /translate returns an unverified Qwen statement with a placeholder. Proof sketches
are rejected. The placeholder /prove endpoint has been removed. POST /formalize
and /verify remain. Verification success alone allows sorry. No retrieval or repair
service is advertised. The shell helper takes one local file and uses the host Lake project.

Each compiler invocation runs in a unique temporary directory inside the Lake workspace.
Timeout is 120 seconds per call, exit 124. A request can include several calls.
Equivalence runs all directions together. Partial failures require mapped diagnostics
and the final marker. Global errors produce unknown. Raw compiler output for the batch
appears on the first pair. A failed tactic is inconclusive about mathematical truth.

Deterministic generation caches up to 256 rendered prompt and response pairs in memory
per model. Restart to clear. Sampling bypasses caching. Shortlisted semantic prompts
are batched by stage. Compare cold and warm timings separately. The baseline evaluation
scripts use their own generation paths. Old experiment manifests must keep their original code.

The calibration file freezes the original reviewed development candidates with available
evidence. Only one ranked pair distinguishes faithful from unfaithful. Weights 2 through 8
tie at 20/20. The smallest tied schema coefficient is used. No gain over the previous 4
was measured. Other weights remain provisional. The fresh split is a new eight-case
smoke test. Review the selected statements against the English in
evaluation/results/hybrid_fresh/review.csv before reporting accuracy. Then run
`python evaluation/benchmarks/run_hybrid.py fresh --summarize`.
