"""Prove both directions of all pairs in one elaboration. Fail closed on global errors."""
import re
from app.models.schemas import CandidateEquivalenceResult


def compare(engine, pairs):
    if not pairs:
        return []
    jobs = []
    imports = set()
    for a, b, left, right in pairs:
        x, y = map(engine.extract_proposition, (left, right))
        if any(engine._proposition_has_free_identifiers(p) for p in (x, y)):
            jobs.append(None)
            continue
        imports.update(engine.import_resolver.render_import(x + "\n" + y).splitlines())
        jobs.append((x, y))
    lines = ["import Mathlib"] if "import Mathlib" in imports else sorted(imports)
    owners = {}
    for i, job in enumerate(jobs):
        if job is None:
            continue
        for direction, (x, y) in enumerate((job, job[::-1])):
            block = [f"example : ({x}) → ({y}) := by", "  intro h", "  simpa using h"]
            for line in "\n".join(block).splitlines():
                lines.append(line)
                owners[len(lines)] = (i, direction)
    failed = set()
    out = err = ""
    complete = False
    if owners:
        lines.append('#eval "END_PAIR_CHECKS"')
        result = engine.typecheck_candidate("Pairs.lean", "\n".join(lines) + "\n")
        out, err = result.stdout, result.stderr
        complete = result.returncode == 0
        if result.returncode == 1 and "END_PAIR_CHECKS" in out and not err.strip():
            complete = True
            for line in out.splitlines():
                if not re.search(r"\berror(?:\[[^]]+\])?:", line):
                    continue
                match = re.match(r"^(?:.*[/\\])?Pairs\.lean:(\d+):\d+: error", line)
                owner = owners.get(int(match[1])) if match else None
                if owner is None:
                    complete = False
                    break
                failed.add(owner)
            complete = complete and bool(failed)
    results = []
    for i, (a, b, _, _) in enumerate(pairs):
        valid = jobs[i] is not None
        f, r = (valid and complete and (i, d) not in failed for d in range(2))
        relation = ("invalid" if not valid else "unknown" if not complete else
                    "equivalent" if f and r else f"{a}_stronger" if f else
                    f"{b}_stronger" if r else "unrelated")
        results.append(CandidateEquivalenceResult(
            candidate_a=a, candidate_b=b, forward_proved=f, backward_proved=r,
            equivalent=f and r, relation=relation, stdout=out if i == 0 else "",
            stderr=err if valid else "Undeclared identifiers"))
    return results
