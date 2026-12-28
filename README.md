# Lean Proof Platform

Initial project scaffold for a theorem-proving platform built around a pretrained model plus a strong verification and repair pipeline.

## Directory layout

```text
frontend/        React or Next.js UI for theorem entry and proof sketch workflows
backend/         FastAPI service for orchestration, execution, retrieval, and repair
lean-sandbox/    Dockerized Lean 4 + Mathlib environment and execution artifacts
retrieval/       Indexing, corpora, embeddings, and retrieval assets
evaluation/      Benchmarks, reports, and experiment outputs
shared/          Cross-cutting prompts, schemas, and configs
docs/            Architecture and design notes
scripts/         Local setup and developer automation
```
