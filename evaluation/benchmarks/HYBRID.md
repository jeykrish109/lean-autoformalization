# Hybrid autoformalization

Run from the repository root with the backend virtual environment active and Lake set up.
The runner loads Qwen itself. Stop a separate API process first if memory is tight.

```bash
python evaluation/benchmarks/run_hybrid.py pilot --dry-run
python -u evaluation/benchmarks/run_hybrid.py pilot
cat evaluation/results/hybrid_pilot/hybrid_audit.csv
python -u evaluation/benchmarks/run_hybrid.py development
python -u evaluation/benchmarks/run_hybrid.py heldout
```

Each invocation runs only hybrid. The splits use 1, 20 and 50 inputs respectively.
Rerun the identical command to resume skipped or interrupted work. Completed error
records are retained. For a fresh run use a new name such as `--run hybrid_dev_v2`.
Keep a run name exclusive to one split. The original comparison runner and default
API mode retain their original choices. To request hybrid via POST /formalize send
`{"theorem":"The product of two odd natural numbers is odd.","sampling_mode":"hybrid"}`.

Hybrid requires structure extraction. It adds one direct greedy completion (256 new
tokens maximum, same two demonstrations as the few-shot baseline) to the fast beam.
The direct parser accepts a restricted single Lean statement with a placeholder.
It resolves imports and renames the declaration. Unsupported direct output leaves
the structured pool available. Only model text matching the supported template is
used. This parser is not an execution sandbox. Use a local trusted environment.

The direct candidate comes first for stable score ties. Exact duplicates and supported
alpha-equivalent statements share a representative. Source positions are one-based
in the combined pool after direct parsing. Both sources use the same domain,
counterexample, equivalence and ranking logic. An incorrect extracted structure
can still penalize a faithful direct statement. Additional comparisons may cost time.

Inspect hybrid_audit.csv for direct parse or rejection reasons, compilation and final
selection. Each JSON record in records/ includes direct_output, candidate_origins,
candidate_sources and stage timings under details for completed pipeline calls.
The audit records selection before final independent compilation. Both origins on
one selected candidate indicate agreement after deduplication.

In evaluation/results/hybrid_development/review.csv mark faithful as yes, no or
uncertain after checking meaning against the input and reference. Rebuild summaries
without inference using `python evaluation/benchmarks/run_hybrid.py development --summarize`.
Use the same workflow for heldout. Acceptance allows sorry and measures Lean
elaboration. Report semantic fidelity separately. Earlier inspection of these 50
items makes the new heldout comparison exploratory. Reserve fresh inputs for a
confirmatory evaluation.

## Step 22.4 — soft extraction checks

Use fresh run names after this change, for example
`python -u evaluation/benchmarks/run_hybrid.py pilot --run hybrid_soft_pilot`.
Previous runs have different code hashes. Use the same name for resume or summarization.

Only hybrid uses this policy. Lean errors and safety failures still disqualify candidates.
Domain or binder disagreement with the extracted structure costs 2 points. A bounded
disagreement costs 3. Mismatched domains still skip bounded testing. Conflicts skip
pairwise implication checks, but stay eligible for ranking. Check soft_warnings and
ranking_points on each candidate, plus direct_warnings and selected_warnings in
hybrid_audit.csv. An output with warnings needs particular attention during review.

A single explicit numeric domain and the leading binder contribute +5 or -5.
Agreement of the two generators after deduplication adds 2. Cluster support adds
up to 2. The English judge uses the existing label weights and schema similarity
contributes at most 2 points in either direction. These are initial heuristics.
Up to three eligible candidates receive semantic scoring, reserving a slot for
the eligible direct candidate. Only shortlisted candidates can win. Extraction
is still required. A surviving candidate can still misrepresent the input.
