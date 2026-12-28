"""Replay adaptive development structures with no model calls."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile

root = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(root / "backend"))
from app.models.schemas import StructuredTheorem
from app.services.candidate_generation.hypothesis_repair import recover_hypothesis
from app.services.candidate_generator import CandidateGenerator

g = CandidateGenerator(None, None)
records = root / "evaluation/results/dev20/records"
workspace = root / "lean-sandbox/projects"
changed = []
codes = {}
for i in range(1, 21):
    row = json.loads((records / f"development_{i:02}_1_adaptive.json").read_text())
    s = StructuredTheorem.model_validate(row["details"]["structured"])
    r = recover_hypothesis(row["theorem"], s)
    if r != s:
        changed.append(i)
    if i not in (1, 4, 12):
        continue
    required = {h.statement for h in r.hypotheses}
    if i == 12 and required != {"n > 0"}:
        raise ValueError("Missing positivity assumption")
    variants = [r, *g._expand_structured_candidates(r, limit=6)]
    for v in variants:
        if {h.statement for h in v.hypotheses} != required:
            raise ValueError(f"Structure expansion dropped a premise on {i}")
        for code in g._beam_search_candidates(v, [], 8):
            premises = code.split(":= by")[0].replace("->", "→").split("→")[:-1]
            if any(not any(h in p for p in premises) for h in required):
                raise ValueError(f"Beam dropped a premise on {i}: {code}")
            codes.setdefault(i, code)
print("Changed inputs:", changed)
if changed != [12] or len(codes) != 3:
    raise ValueError("Unexpected replay result")
with tempfile.TemporaryDirectory(dir=workspace) as folder:
    for i, code in codes.items():
        print(i, code, flush=True)
        file = Path(folder) / f"Check{i}.lean"
        file.write_text(code, encoding="utf-8")
        subprocess.run(["lake", "env", "lean", str(file.relative_to(workspace))],
                       cwd=workspace, timeout=300, check=True)
print("3/3 preserved hypotheses and elaborated")
