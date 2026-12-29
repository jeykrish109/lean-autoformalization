# Local Lean worker

Run `python -u evaluation/benchmarks/check_worker.py` from the root with the
backend environment active. It uses real Mathlib and does not load Qwen. It
checks a cold valid statement, a mixed batch, a distinct valid statement, then
a cache hit. The cold run includes imports. The warm and cold inputs differ,
so these timings are diagnostic only.

If it passes, start a local server with:

```bash
cd backend
LEAN_PERSISTENT=1 python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

The flag is opt-in on macOS and Linux. A single serialized Lean language server
keeps an open document for generated full Mathlib statements. It requires a matching
document version, a completed diagnostics wait and a unique end marker. Protocol
failures disable it and use the remaining time for a CLI attempt if available.
Restart without the flag for the normal CLI. The worker is local and trusted.
Keep verification of arbitrary input separate. The worker never handles /verify.

The in-memory cache holds up to 128 successful generated compilations per process.
It keys on exact source and filename and resets on workspace, toolchain, manifest,
lakefile or worker-mode changes. Restart after changing compiled dependencies or
local modules. Candidate compiler calls are serialized, so waiting for the lock
can add to request time. The 120-second limit applies per compilation.

Mixed batches retain candidates with explicit sorry warnings when all errors map
to declarations. Missing diagnostics and global failures can require isolated checks.
A skipped bounded check is inconclusive. Identifier matching is still a heuristic.
