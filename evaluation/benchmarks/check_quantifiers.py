"""Check saved structures without Qwen. Run from the project root."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile

root = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(root / "backend"))
from app.models.schemas import StructuredTheorem
from app.services.candidate_generation.quantifier_repair import normalize_quantifiers
from app.services.candidate_generator import CandidateGenerator

g = CandidateGenerator(None, None)
expected = {
    3: "∀ n : ℕ, ∃ m : ℕ, m > n",
    16: "∃! n : ℕ, n ^ 2 = 0",
    17: "∀ n : ℕ, ∃ m : ℕ, ∃ k : ℕ, m > n ∧ k > m",
    20: "∃ r : ℚ, 0 < r ∧ r < 1",
}
records = root / "evaluation/results/dev20/records"
workspace = root / "lean-sandbox/projects"
changed, codes = [], {}
for i in range(1, 21):
    row = json.loads((records / f"development_{i:02}_1_adaptive.json").read_text())
    s = StructuredTheorem.model_validate(row["details"]["structured"])
    r = normalize_quantifiers(row["theorem"], s)
    if s != r:
        changed.append(i)
    if i in expected:
        code = g._beam_search_candidates(r, [], 8)[0]
        print(i, code, flush=True)
        if "".join(code.split()).split("theoremcand1:")[-1].split(":=by")[0] != "".join(expected[i].split()):
            raise ValueError(f"Unexpected statement for {i}")
        if i == 16 and g._quantifier_choice_options(r) != [("exists_unique",)]:
            raise ValueError("Check the beam.py quantifier edit")
        codes[i] = code
print("Changed inputs:", changed, flush=True)
if changed != [16, 17, 20]:
    raise ValueError("Unexpected change")
passed = 0
with tempfile.TemporaryDirectory(dir=workspace) as folder:
    for i, code in codes.items():
        path = Path(folder) / f"Check{i}.lean"
        path.write_text(code, encoding="utf-8")
        result = subprocess.run(["lake", "env", "lean", str(path.relative_to(workspace))],
                                cwd=workspace, timeout=300)
        passed += result.returncode == 0
print(f"{passed}/4 matched and elaborated")
sys.exit(int(passed != 4))
