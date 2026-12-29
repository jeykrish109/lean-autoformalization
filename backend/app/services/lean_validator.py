from pathlib import Path
from app.services.binders import ALIASES, PREFIX, parse_binders
from app.services.lean_import_resolver import LeanImportResolver
from app.services.batch_compiler import BatchCompiler
import re
import subprocess
from app.services.import_retry import should_retry_import

from app.models.schemas import (
    CandidateCheckResult,
    CandidateCluster,
    CandidateEquivalenceResult,
    StructuredTheorem,
)


DOMAIN_MISMATCH = "Candidate domain does not match extracted structure"


class LeanValidator:
    def __init__(
        self,
        workspace_dir: Path,
        use_batching: bool = False,
    ) -> None:

        self.workspace_dir = workspace_dir
        self.import_resolver = LeanImportResolver()
        self.batch_compiler = BatchCompiler()
        self.use_batching = use_batching

    def validate_candidates(
        self,
        structured: StructuredTheorem,
        candidates: list[str],
    ) -> list[CandidateCheckResult]:
        return self.typecheck_candidates(structured, candidates)


    def can_batch_candidates(
        self,
        candidates: list[str],
    ) -> bool:

        if len(candidates) < 2:
            return False

        pattern = re.compile(
            r"import Mathlib(?:\.\w+)*\n\n"
            r"theorem (cand\d+) : ([^\n]+) := by\n"
            r"  sorry\s*"
        )

        theorem_names = set()

        for candidate in candidates:

            match = pattern.fullmatch(candidate)

            if match is None:
                return False

            theorem_name = match.group(1)
            proposition = match.group(2)

            if theorem_name in theorem_names:
                return False

            if re.search(r"\bcand\d+\b", proposition):
                return False

            theorem_names.add(theorem_name)

        return True

    def typecheck_candidates(
        self,
        structured: StructuredTheorem,
        candidates: list[str],
    ) -> list[CandidateCheckResult]:

        results: list[CandidateCheckResult] = []

        batch_results = {}

        batching_enabled = (
            self.use_batching
            and self.can_batch_candidates(candidates)
        )

        if batching_enabled:

            batch_results = (
                self.batch_compiler.compile_candidates(
                    candidates,
                    self.workspace_dir,
                )
            )

        for index, candidate in enumerate(candidates, start=1):

            filename = f"Candidate{index}.lean"

            if batching_enabled:
                completed = batch_results[index]

            else:
                completed = self.typecheck_candidate(
                    filename,
                    candidate,
                )

            if (
                completed.returncode not in (0, 124)
                and candidate.startswith("import Mathlib.")
                and should_retry_import(candidate, completed)
            ):
                print(
                    f"[IMPORT FALLBACK] {filename}",
                    flush=True,
                )

                _, _, remaining_code = candidate.partition("\n")

                candidate = f"import Mathlib\n{remaining_code}"

                if batching_enabled:
                    completed = self.batch_compiler.execute_source(
                        source=candidate,
                        workspace_dir=self.workspace_dir,
                        filename=filename,
                    )
                else:
                    completed = self.typecheck_candidate(
                        filename,
                        candidate,
                    )

            compiles = completed.returncode == 0
            safety = self.validate_candidate_safety(
                structured,
                candidate,
                completed.stdout,
                completed.stderr,
                completed.returncode,
            )
            score = self.score_candidate(
                candidate,
                compiles,
                completed.stdout,
                completed.stderr,
                safety["rejection_reasons"],
            )

            results.append(
                CandidateCheckResult(
                    candidate_id=f"cand{index}",
                    lean_code=candidate,
                    compiles=compiles,
                    stdout=completed.stdout,
                    stderr=completed.stderr,
                    score=score,
                    parse_ok=safety["parse_ok"],
                    typecheck_ok=safety["typecheck_ok"],
                    uses_sorry=safety["uses_sorry"],
                    uses_admit=safety["uses_admit"],
                    uses_axiom=safety["uses_axiom"],
                    has_trivial_assumption=safety["has_trivial_assumption"],
                    domain_matches_expected=safety["domain_matches_expected"],
                    rejection_reasons=safety["rejection_reasons"],
                )
            )

        results.sort(key=lambda item: item.score, reverse=True)
        return results

    def typecheck_candidate(self, filename: str, code: str) -> subprocess.CompletedProcess[str]:
        file_path = self.workspace_dir / filename
        file_path.write_text(code, encoding="utf-8")

        return subprocess.run(
            ["lake", "env", "lean", filename],
            cwd=self.workspace_dir,
            capture_output=True,
            text=True,
            check=False,
        )

    def score_candidate(
        self,
        code: str,
        compiles: bool,
        stdout: str,
        stderr: str,
        rejection_reasons: list[str],
    ) -> int:
        del stdout
        score = 0
        if compiles:
            score += 100
        else:
            score -= 100

        if "∀" in code:
            score += 5

        if "forall" in code:
            score -= 3

        if stderr.strip():
            score -= 20

        score -= 25 * len(rejection_reasons)

        return score

    def validate_candidate_safety(
        self,
        structured: StructuredTheorem,
        code: str,
        stdout: str,
        stderr: str,
        returncode: int,
    ) -> dict:
        del stdout, stderr
        parse_ok = returncode == 0
        typecheck_ok = returncode == 0

        uses_sorry, uses_admit = self.uses_placeholder_proof(code)
        uses_axiom = self.introduces_axiom(code)
        has_trivial_assumption = self.has_trivial_assumption(code)
        domain_matches_expected = self.domain_matches_expected(structured, code)
        has_undeclared_identifiers = self.has_undeclared_identifiers(structured, code)

        rejection_reasons = self.build_rejection_reasons(
            parse_ok=parse_ok,
            typecheck_ok=typecheck_ok,
            uses_admit=uses_admit,
            uses_axiom=uses_axiom,
            has_trivial_assumption=has_trivial_assumption,
            domain_matches_expected=domain_matches_expected,
            has_undeclared_identifiers=has_undeclared_identifiers,
        )

        return {
            "parse_ok": parse_ok,
            "typecheck_ok": typecheck_ok,
            "uses_sorry": uses_sorry,
            "uses_admit": uses_admit,
            "uses_axiom": uses_axiom,
            "has_trivial_assumption": has_trivial_assumption,
            "domain_matches_expected": domain_matches_expected,
            "rejection_reasons": rejection_reasons,
        }

    def uses_placeholder_proof(self, code: str) -> tuple[bool, bool]:
        lowered = code.lower()
        uses_sorry = "sorry" in lowered
        uses_admit = "admit" in lowered
        return uses_sorry, uses_admit

    def introduces_axiom(self, code: str) -> bool:
        lowered = code.lower()
        return "axiom " in lowered or "\naxiom " in lowered

    def has_trivial_assumption(self, code: str) -> bool:
        suspicious_patterns = [
            ": False",
            "False →",
            "false →",
            "0 = 1",
            "1 = 0",
        ]
        return any(pattern in code for pattern in suspicious_patterns)

    def has_undeclared_identifiers(self, structured: StructuredTheorem, code: str) -> bool:
        try:
            proposition = self.extract_proposition(code)
        except ValueError:
            return True
        known_names = set()  # Only actual Lean binders introduce local names.
        free_names = self._extract_free_identifiers(proposition, known_names)
        return bool(free_names)

    def domain_matches_expected(self, structured: StructuredTheorem, code: str) -> bool:
        if not structured.variables:
            return True

        try:
            body = self.extract_proposition(code)

            expected = {
                v.name: ALIASES.get(v.type, v.type)
                for v in structured.variables
            }

            actual = {}

            while len(actual) < len(expected):
                match = PREFIX.match(body)

                if not match:
                    return False

                group = parse_binders(match[1])

                if actual.keys() & group.keys():
                    return False

                actual.update(group)
                body = body[match.end():]

            # Compare the ordered type signature. Variable spelling is local.
            return tuple(actual.values()) == tuple(expected.values())

        except ValueError:
            return False

    def build_rejection_reasons(
        self,
        parse_ok: bool,
        typecheck_ok: bool,
        uses_admit: bool,
        uses_axiom: bool,
        has_trivial_assumption: bool,
        domain_matches_expected: bool,
        has_undeclared_identifiers: bool,
    ) -> list[str]:
        reasons: list[str] = []

        if not parse_ok:
            reasons.append("Lean parse failed")
        if not typecheck_ok:
            reasons.append("Lean typecheck failed")
        if uses_admit:
            reasons.append("Candidate uses admit")
        if uses_axiom:
            reasons.append("Candidate introduces an axiom")
        if has_trivial_assumption:
            reasons.append("Candidate contains a trivializing assumption")
        if not domain_matches_expected:
            reasons.append(DOMAIN_MISMATCH)
        if has_undeclared_identifiers:
            reasons.append("Candidate introduces undeclared identifiers")

        return reasons

    def extract_proposition(self, code: str) -> str:
        marker = " : "
        end_marker = " := by"

        start = code.find(marker)
        end = code.find(end_marker)

        if start == -1 or end == -1 or end <= start:
            raise ValueError(f"Could not extract proposition from candidate:\n{code}")

        return code[start + len(marker) : end].strip()

    def check_candidate_equivalence(
        self,
        code_a: str,
        code_b: str,
        name_a: str,
        name_b: str,
    ) -> dict:
        prop_a = self.extract_proposition(code_a)
        prop_b = self.extract_proposition(code_b)

        if self._proposition_has_free_identifiers(prop_a) or self._proposition_has_free_identifiers(prop_b):
            return {
                "candidate_a": name_a,
                "candidate_b": name_b,
                "forward_proved": False,
                "backward_proved": False,
                "equivalent": False,
                "stdout": "",
                "stderr": "Skipped equivalence check: proposition contains undeclared identifiers.",
                "relation": "invalid",
            }

        forward_result = self.check_implication(
            prop_a,
            prop_b,
            f"{name_a}_to_{name_b}",
            f"Forward_{name_a}_{name_b}.lean",
        )
        backward_result = self.check_implication(
            prop_b,
            prop_a,
            f"{name_b}_to_{name_a}",
            f"Backward_{name_a}_{name_b}.lean",
        )

        forward_proved = forward_result.returncode == 0
        backward_proved = backward_result.returncode == 0
        equivalent = forward_proved and backward_proved

        if forward_proved and backward_proved:
            relation = "equivalent"
        elif forward_proved:
            relation = f"{name_a}_stronger"
        elif backward_proved:
            relation = f"{name_b}_stronger"
        else:
            relation = "unrelated"

        combined_stdout = (
            f"[forward]\n{forward_result.stdout}\n[backward]\n{backward_result.stdout}"
        )
        combined_stderr = (
            f"[forward]\n{forward_result.stderr}\n[backward]\n{backward_result.stderr}"
        )

        return {
            "candidate_a": name_a,
            "candidate_b": name_b,
            "forward_proved": forward_proved,
            "backward_proved": backward_proved,
            "equivalent": equivalent,
            "stdout": combined_stdout,
            "stderr": combined_stderr,
            "relation": relation,
        }

    def _proposition_has_free_identifiers(self, proposition: str) -> bool:
        return bool(self._extract_free_identifiers(proposition, set()))

    def _extract_free_identifiers(self, proposition: str, initial_known_names: set[str]) -> set[str]:
        known_names = set(initial_known_names)
        remaining = proposition.strip()

        while True:
            quantified = self._split_leading_quantifier(remaining)
            if quantified is None:
                break
            binder_names, body = quantified
            known_names.update(binder_names)
            remaining = body

        known_names.update(self._extract_local_quantifier_names(remaining))

        identifiers = set(re.findall(r"[A-Za-z_][A-Za-z0-9_]*", remaining))
        ignored = {
            "Even",
            "Odd",
            "Prime",
            "Nat",
            "Int",
            "Real",
            "Rat",
            "Prop",
            "forall",
            "exists",
            "exists_unique",
            "True",
            "False",
            "by",
        }
        free_names = {identifier for identifier in identifiers if identifier not in ignored}
        return free_names - known_names

    def _split_leading_quantifier(self, proposition: str) -> tuple[set[str], str] | None:
        proposition = proposition.strip()

        match = PREFIX.match(proposition)

        if not match:
            return None

        try:
            binder_names = set(parse_binders(match[1]))
            body = proposition[match.end():].strip()
            return binder_names, body

        except ValueError:
            return None

    def _extract_local_quantifier_names(self, proposition: str) -> set[str]:
        matches = re.findall(
            r"(?:∀|∃|∃!|forall|exists|exists_unique)\s+([A-Za-z_][A-Za-z0-9_]*)\s*(?::\s*[A-Za-zℕℤℝℚ]+)?\s*,",
            proposition,
        )
        return set(matches)

    def check_equivalence_pairs(
        self,
        candidates: list[CandidateCheckResult],
    ) -> list[CandidateEquivalenceResult]:
        results: list[CandidateEquivalenceResult] = []
        valid_candidates = [
            candidate
            for candidate in candidates
            if candidate.compiles
            and candidate.domain_matches_expected
            and not candidate.has_trivial_assumption
        ]

        for i in range(len(valid_candidates)):
            for j in range(i + 1, len(valid_candidates)):
                cand_a = valid_candidates[i]
                cand_b = valid_candidates[j]

                check = self.check_candidate_equivalence(
                    cand_a.lean_code,
                    cand_b.lean_code,
                    cand_a.candidate_id,
                    cand_b.candidate_id,
                )

                results.append(
                    CandidateEquivalenceResult(
                        candidate_a=check["candidate_a"],
                        candidate_b=check["candidate_b"],
                        forward_proved=check["forward_proved"],
                        backward_proved=check["backward_proved"],
                        equivalent=check["equivalent"],
                        stdout=check["stdout"],
                        stderr=check["stderr"],
                        relation=check["relation"],
                    )
                )

        return results

    def check_implication(self, prop_a: str, prop_b: str, theorem_name: str, filename: str) -> subprocess.CompletedProcess[str]:

        combined_expression = f"{prop_a}\n{prop_b}"

        import_statement = (
            self.import_resolver.render_import(
                combined_expression
            )
        )

        implication_code = f"""{import_statement}

def F1 : Prop := {prop_a}
def F2 : Prop := {prop_b}

theorem {theorem_name} : F1 → F2 := by
  intro h
  simpa [F1, F2] using h
"""

        return self.typecheck_candidate(
            filename,
            implication_code,
        )

    def build_equivalence_clusters(
        self,
        candidates: list[CandidateCheckResult],
        checks: list[CandidateEquivalenceResult],
    ) -> list[CandidateCluster]:
        adjacency: dict[str, set[str]] = {
            candidate.candidate_id: set() for candidate in candidates
        }

        for check in checks:
            if check.relation == "equivalent":
                adjacency[check.candidate_a].add(check.candidate_b)
                adjacency[check.candidate_b].add(check.candidate_a)

        visited: set[str] = set()
        clusters: list[CandidateCluster] = []
        cluster_index = 1

        for candidate_id in adjacency:
            if candidate_id in visited:
                continue

            stack = [candidate_id]
            component: list[str] = []

            while stack:
                current = stack.pop()
                if current in visited:
                    continue

                visited.add(current)
                component.append(current)
                stack.extend(adjacency[current] - visited)

            clusters.append(
                CandidateCluster(
                    cluster_id=f"cluster_{cluster_index}",
                    members=sorted(component),
                    size=len(component),
                )
            )
            cluster_index += 1

        return clusters

    def build_cluster_lookup(
        self,
        clusters: list[CandidateCluster],
    ) -> dict[str, dict[str, str | int]]:
        lookup: dict[str, dict[str, str | int]] = {}

        for cluster in clusters:
            for member in cluster.members:
                lookup[member] = {
                    "cluster_id": cluster.cluster_id,
                    "cluster_size": cluster.size,
                }

        return lookup

    def attach_cluster_metadata(
        self,
        candidates: list[CandidateCheckResult],
        cluster_lookup: dict[str, dict[str, str | int]],
    ) -> list[CandidateCheckResult]:
        updated_candidates: list[CandidateCheckResult] = []

        for candidate in candidates:
            cluster_info = cluster_lookup.get(candidate.candidate_id, {})
            updated_candidates.append(
                CandidateCheckResult(
                    candidate_id=candidate.candidate_id,
                    lean_code=candidate.lean_code,
                    compiles=candidate.compiles,
                    stdout=candidate.stdout,
                    stderr=candidate.stderr,
                    score=candidate.score,
                    parse_ok=candidate.parse_ok,
                    typecheck_ok=candidate.typecheck_ok,
                    uses_sorry=candidate.uses_sorry,
                    uses_admit=candidate.uses_admit,
                    uses_axiom=candidate.uses_axiom,
                    has_trivial_assumption=candidate.has_trivial_assumption,
                    domain_matches_expected=candidate.domain_matches_expected,
                    rejection_reasons=candidate.rejection_reasons,
                    equivalence_cluster_id=cluster_info.get("cluster_id"),
                    equivalence_cluster_size=cluster_info.get("cluster_size"),
                )
            )

        return updated_candidates
