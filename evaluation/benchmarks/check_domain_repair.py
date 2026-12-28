"""Replay stored structures and check the affected statement with local Lean."""
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile

root = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(root / "backend"))
from app.models.schemas import StructuredTheorem
from app.services.candidate_generator import CandidateGenerator
from app.services.candidate_generation.domain_repair import preserve_domain

records = root / "evaluation/results/dev20/records"
workspace = root / "lean-sandbox/projects"
generator = CandidateGenerator(None, None)
changed = []
for i in range(1, 21):
    path = records / f"development_{i:02}_1_adaptive.json"
    row = json.loads(path.read_text())
    original = StructuredTheorem.model_validate(row["details"]["structured"])
    repaired = preserve_domain(row["theorem"], original)
    if repaired != original:
        changed.append(i)
    if i == 10:
        if repaired.variables[0].type != "Int" or repaired.conclusion.replace(" ", "") != "i≥0":
            raise ValueError("Integer control changed meaning")
    if i == 8:
        code = generator._beam_search_candidates(repaired, [], 8)[0]
        print(code, flush=True)
        if "∀n:ℕ,n=n^2:=by" not in re.sub(r"\s+", "", code):
            raise ValueError("Unexpected domain or statement")
print("Changed adaptive inputs:", changed, flush=True)
if changed != [8, 10]:
    raise ValueError("Unexpected changes in dev20")
with tempfile.TemporaryDirectory(dir=workspace) as folder:
    file = Path(folder) / "Check08.lean"
    file.write_text(code, encoding="utf-8")
    subprocess.run(["lake", "env", "lean", str(file.relative_to(workspace))],
                   cwd=workspace, check=True, timeout=300)
print("08 matched and elaborated")
