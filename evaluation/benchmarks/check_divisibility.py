"""Replay dev20 without model inference or changes to the saved records."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile

root = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(root / "backend"))
from app.models.schemas import StructuredTheorem
from app.services.candidate_generator import CandidateGenerator
from app.services.candidate_generation.divisibility import normalize_divisibility

records = root / "evaluation/results/dev20/records"
workspace = root / "lean-sandbox/projects"
generator = CandidateGenerator(None, None)
expected = {
    "05": "∀ n : ℕ, 6 ∣ n → 3 ∣ n",
    "06": "∀ n : ℕ, Odd n → 3 ∣ n",
    "11": "∀ n : ℕ, 3 ∣ n ∧ 5 ∣ n → 15 ∣ n",
    "15": "∃ n : ℕ, n > 15 ∧ 7 ∣ n",
}
passed = 0
with tempfile.TemporaryDirectory(dir=workspace) as folder:
    for i, target in expected.items():
        row = json.loads((records / f"development_{i}_1_adaptive.json").read_text())
        s = StructuredTheorem.model_validate(row["details"]["structured"])
        fixed = normalize_divisibility(row["theorem"], s)
        code = generator._beam_search_candidates(fixed, [], 8)[0]
        print(i, code, flush=True)
        if f" : {target} := by" not in code:
            print("Unexpected rendering. Expected", target)
            continue
        path = Path(folder) / f"Check{i}.lean"
        path.write_text(code, encoding="utf-8")
        p = subprocess.run(["lake", "env", "lean", str(path.relative_to(workspace))],
                           cwd=workspace, timeout=180)
        passed += int(p.returncode == 0)
print(f"{passed}/4 matched and elaborated")
sys.exit(int(passed != 4))
