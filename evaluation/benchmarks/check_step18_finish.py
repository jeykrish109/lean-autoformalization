"""Offline replay. Use --python-only to skip local Lean."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile

root = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(root / "backend"))
from app.models.schemas import StructuredTheorem, SemanticSchema
from app.services.candidate_generator import CandidateGenerator
from app.services.candidate_generation.connectives import normalize_connectives
from app.services.backtranslation_normalization import normalize_backtranslation

g = CandidateGenerator(None, None)
expected = {13:"∀ n : ℕ, Odd n ↔ Odd (n ^ 2)",14:"∀ z : ℤ, z > 0 ↔ z ≠ 0",
            18:"∀ n : ℕ, ¬ (Odd n ∧ Even n)",19:"∀ z : ℤ, ¬ (z ^ 2 = 1)"}
records = root / "evaluation/results/dev20/records"
workspace = root / "lean-sandbox/projects"
codes = {}
for i in range(1,21):
    row = json.loads((records / f"development_{i:02}_1_adaptive.json").read_text())
    data = row["details"]
    s = StructuredTheorem.model_validate(data["structured"])
    r = normalize_connectives(row["theorem"],s)
    if i in expected:
        code = g._beam_search_candidates(r,[],8)[0]
        print(i,code,flush=True)
        statement = code.split("theorem cand1 : ")[-1].split(":= by")[0].strip()
        if statement != expected[i]:
            raise ValueError((i,statement))
        codes[i] = code
    elif r != s:
        raise ValueError(f"Unexpected rewrite on {i}")
    if i in (1,2,3,4):
        b = normalize_backtranslation(data["backtranslation"],SemanticSchema.model_validate(data["backtranslation_semantic_schema"]))
        orig = data["original_semantic_schema"]
        if sorted(b.assumptions)!=sorted(orig["assumptions"]) or b.conclusion!=orig["conclusion"]:
            raise ValueError((i,b,orig))
print("20 structures checked, 4 backtranslations matched assumptions and conclusions")
if "--python-only" not in sys.argv:
    with tempfile.TemporaryDirectory(dir=workspace) as folder:
        for i,code in codes.items():
            path = Path(folder)/f"Check{i}.lean"
            path.write_text(code,encoding="utf-8")
            subprocess.run(["lake","env","lean",str(path.relative_to(workspace))],cwd=workspace,timeout=300,check=True)
    print("4/4 statements elaborated")
