from app.models.schemas import CandidateCheckResult, StructuredTheorem, CounterexampleCheckResult, CounterexampleWitness
from app.services.binders import parse_binders
from dataclasses import dataclass
from typing import TypeAlias


@dataclass(frozen=True)
class VarTerm:
    name: str

@dataclass(frozen=True)
class ConstTerm:
    value: int

@dataclass(frozen=True)
class AddTerm:
    left: "Term"
    right: "Term"

@dataclass(frozen=True)
class MulTerm:
    left: "Term"
    right: "Term"

@dataclass(frozen=True)
class PowTerm:
    base: "Term"
    exponent: int


Term: TypeAlias = VarTerm | ConstTerm | AddTerm | MulTerm | PowTerm

@dataclass(frozen=True)
class PredicateAtom:
    name: str
    term: Term

@dataclass(frozen=True)
class CompareAtom:
    left: Term
    op: str
    right: Term

Atom: TypeAlias = PredicateAtom | CompareAtom


@dataclass(frozen=True)
class ImplicationFormula:
    premise: "Formula"
    conclusion: "Formula"

@dataclass(frozen=True)
class AndFormula:
    left: "Formula"
    right: "Formula"

@dataclass(frozen=True)
class OrFormula:
    left: "Formula"
    right: "Formula"

@dataclass(frozen=True)
class NotFormula:
    body: "Formula"

@dataclass(frozen=True)
class ForallFormula:
    variable_names: tuple[str, ...]
    body: "Formula"

@dataclass(frozen=True)
class ExistsFormula:
    variable_names: tuple[str, ...]
    body: "Formula"

@dataclass(frozen=True)
class ExistsUniqueFormula:
    variable_names: tuple[str, ...]
    body: "Formula"

@dataclass(frozen=True)
class IffFormula:
    left: "Formula"
    right: "Formula"

Formula: TypeAlias = (
    Atom
    | ImplicationFormula
    | AndFormula
    | OrFormula
    | NotFormula
    | ForallFormula
    | ExistsFormula
    | ExistsUniqueFormula
    | IffFormula
)

class CounterexampleValidator:
    def check_candidates(self, structured: StructuredTheorem, candidates: list[CandidateCheckResult]):
        results: list[CounterexampleCheckResult] = []
        bound = 20

        for candidate in candidates:
            if not candidate.compiles:
                results.append(
                    CounterexampleCheckResult(
                        candidate_id=candidate.candidate_id,
                        tested=False,
                        passed=False,
                        reason=("Skipped counterexample search: verification timed out."
                                if candidate.timed_out else
                                "Skipped counterexample search: candidate does not compile."),
                        witness=None,
                        checked_domain=structured.domain,
                        search_bound=bound,
                    )
                )
                continue

            if not candidate.domain_matches_expected:
                results.append(
                    CounterexampleCheckResult(
                        candidate_id=candidate.candidate_id,
                        tested=False,
                        passed=False,
                        reason="Skipped counterexample search: candidate domain does not match expected structure.",
                        witness=None,
                        checked_domain=structured.domain,
                        search_bound=bound,
                    )
                )
                continue

            if candidate.has_trivial_assumption:
                results.append(
                    CounterexampleCheckResult(
                        candidate_id=candidate.candidate_id,
                        tested=False,
                        passed=False,
                        reason="Skipped counterexample search: candidate contains a trivializing assumption.",
                        witness=None,
                        checked_domain=structured.domain,
                        search_bound=bound,
                    )
                )
                continue

            results.append(self.check_candidate(structured, candidate))

        return results

    
    def parse_candidate_formula(self, proposition: str):
        quantified = self._split_leading_quantifier(proposition)
        if quantified is not None:
            quantifier_kind, variable_names, body = quantified
            parsed_body = self.parse_candidate_formula(body)
            return self._wrap_quantified_formula(
                parsed_body,
                quantifier_kind,
                variable_names,
            )

        parts = self._split_top_level_arrow(proposition)

        if len(parts) == 1:
            return self.parse_formula(parts[0].strip())

        if len(parts) >= 2:
            conclusion: Formula = self.parse_formula(parts[-1].strip())
            for piece in reversed(parts[:-1]):
                conclusion = ImplicationFormula(
                    premise=self.parse_formula(piece.strip()),
                    conclusion=conclusion,
                )
            return conclusion

        raise ValueError(f"Unsupported proposition shape: {proposition}") 

    def parse_formula(self, text: str) -> Formula:
        text = text.strip()
        if text.startswith("(") and text.endswith(")"):
            inner = text[1:-1].strip()
            if self._parens_wrap_entire_text(text):
                return self.parse_formula(inner)

        if text.startswith("¬"):
            return NotFormula(body=self.parse_formula(text[1:].strip()))

        if text.startswith("not "):
            return NotFormula(body=self.parse_formula(text[len("not "):].strip()))

        quantified = self._split_leading_quantifier(text)
        if quantified is not None:
            quantifier_kind, variable_names, body = quantified
            parsed_body = self.parse_formula(body)
            return self._wrap_quantified_formula(
                parsed_body,
                quantifier_kind,
                variable_names,
            )

        iff_parts = self._split_top_level_operator(text, ["↔"])
        if len(iff_parts) > 1:
            if len(iff_parts) != 2:
                raise ValueError(f"Unsupported biconditional shape: {text}")
            return IffFormula(
                left=self.parse_formula(iff_parts[0].strip()),
                right=self.parse_formula(iff_parts[1].strip()),
            )

        and_parts = self._split_top_level_and(text)
        if len(and_parts) > 1:
            formula = self.parse_formula(and_parts[0].strip())
            for piece in and_parts[1:]:
                formula = AndFormula(
                    left=formula,
                    right=self.parse_formula(piece.strip()),
                )
            return formula

        or_parts = self._split_top_level_operator(text, ["∨"])
        if len(or_parts) > 1:
            formula = self.parse_formula(or_parts[0].strip())
            for piece in or_parts[1:]:
                formula = OrFormula(
                    left=formula,
                    right=self.parse_formula(piece.strip()),
                )
            return formula

        return self.parse_atom(text)
    
    def parse_atom(self, text: str):
        text = text.strip()
        if text.startswith("(") and text.endswith(")"):
            return self.parse_atom(text[1:-1].strip())

        if text.startswith("Even "):
            return PredicateAtom(
                name="Even",
                term=self.parse_term(text[len("Even "):].strip()),
            )

        if text.startswith("Odd "):
            return PredicateAtom(
                name="Odd",
                term=self.parse_term(text[len("Odd "):].strip()),
            )

        if text.startswith("Prime "):
            return PredicateAtom(
                name="Prime",
                term=self.parse_term(text[len("Prime "):].strip()),
            )

        for op in [">=", "<=", ">", "<", "="]:
            if op in text:
                left_text, right_text = text.split(op, 1)
                return CompareAtom(
                    left=self.parse_term(left_text.strip()),
                    op=op,
                    right=self.parse_term(right_text.strip()),
                )

        raise ValueError(f"Unsupported atom: {text}")
        
    def _split_top_level_arrow(self, text: str) -> list[str]:
        depth = 0
        pieces: list[str] = []
        current: list[str] = []

        i = 0
        while i < len(text):
            ch = text[i]

            if ch == "(":
                depth += 1
            elif ch == ")":
                depth -= 1

            if depth == 0 and text[i:i + 1] == "→":
                pieces.append("".join(current).strip())
                current = []
                i += 1
                continue

            if depth == 0 and text[i:i + 2] == "->":
                pieces.append("".join(current).strip())
                current = []
                i += 2
                continue

            current.append(ch)
            i += 1

        pieces.append("".join(current).strip())
        return pieces

    def _split_top_level_and(self, text: str) -> list[str]:
        return self._split_top_level_operator(text, ["∧"])

    def _split_top_level_operator(self, text: str, operators: list[str]) -> list[str]:
        depth = 0
        pieces: list[str] = []
        current: list[str] = []
        i = 0

        while i < len(text):
            ch = text[i]

            if ch == "(":
                depth += 1
            elif ch == ")":
                depth -= 1

            if depth == 0:
                matched = False
                for operator in operators:
                    if text[i:i + len(operator)] == operator:
                        pieces.append("".join(current).strip())
                        current = []
                        i += len(operator)
                        matched = True
                        break
                if matched:
                    continue

            current.append(ch)
            i += 1

        pieces.append("".join(current).strip())
        return pieces

    def _parens_wrap_entire_text(self, text: str) -> bool:
        depth = 0
        for index, ch in enumerate(text):
            if ch == "(":
                depth += 1
            elif ch == ")":
                depth -= 1
                if depth == 0 and index != len(text) - 1:
                    return False
        return depth == 0
    
    def parse_term(self, text: str) -> Term:
        text = text.strip()

        if text.startswith("(") and text.endswith(")"):
            return self.parse_term(text[1:-1].strip())

        if text.isdigit():
            return ConstTerm(int(text))

        if text.isidentifier():
            return VarTerm(text)

        if " ^ " in text:
            left, right = text.split(" ^ ", 1)
            if not right.strip().isdigit():
                raise ValueError(f"Unsupported exponent: {text}")
            return PowTerm(
                base=self.parse_term(left.strip()),
                exponent=int(right.strip()),
            )

        if " + " in text:
            left, right = text.split(" + ", 1)
            return AddTerm(
                left=self.parse_term(left.strip()),
                right=self.parse_term(right.strip()),
            )

        if " * " in text:
            left, right = text.split(" * ", 1)
            return MulTerm(
                left=self.parse_term(left.strip()),
                right=self.parse_term(right.strip()),
            )

        raise ValueError(f"Unsupported term: {text}")
    
    def parse_structured_formula(self, structured: StructuredTheorem) -> Formula:
        assumptions = [self.parse_formula(hyp.statement) for hyp in structured.hypotheses]
        conclusion = self.parse_formula(structured.conclusion)

        primary_quantifier = structured.quantifiers[0].lower() if structured.quantifiers else "forall"
        variable_names = tuple(variable.name for variable in structured.variables)

        if primary_quantifier == "exists":
            if assumptions:
                formula: Formula = conclusion
                for assumption in reversed(assumptions):
                    formula = AndFormula(
                        left=assumption,
                        right=formula,
                    )
                return ExistsFormula(variable_names=variable_names, body=formula)
            return ExistsFormula(variable_names=variable_names, body=conclusion)

        if primary_quantifier == "exists_unique":
            if assumptions:
                formula = conclusion
                for assumption in reversed(assumptions):
                    formula = AndFormula(
                        left=assumption,
                        right=formula,
                    )
                return ExistsUniqueFormula(variable_names=variable_names, body=formula)
            return ExistsUniqueFormula(variable_names=variable_names, body=conclusion)

        if not assumptions:
            if primary_quantifier == "forall" and variable_names:
                return ForallFormula(variable_names=variable_names, body=conclusion)
            return conclusion

        if len(assumptions) == 1:
            formula = ImplicationFormula(
                premise=assumptions[0],
                conclusion=conclusion,
            )
            if primary_quantifier == "forall" and variable_names:
                return ForallFormula(variable_names=variable_names, body=formula)
            return formula

        formula: Formula = conclusion
        for assumption in reversed(assumptions):
            formula = ImplicationFormula(
                premise=assumption,
                conclusion=formula,
            )
        if primary_quantifier == "forall" and variable_names:
            return ForallFormula(variable_names=variable_names, body=formula)
        return formula
    
    def eval_term(self, term: Term, assignment: dict[str, int]) -> int:
        if isinstance(term, VarTerm):
            if term.name not in assignment:
                raise ValueError(f"Unbound variable in bounded evaluation: {term.name}")
            return assignment[term.name]

        if isinstance(term, ConstTerm):
            return term.value

        if isinstance(term, AddTerm):
            return self.eval_term(term.left, assignment) + self.eval_term(term.right, assignment)

        if isinstance(term, MulTerm):
            return self.eval_term(term.left, assignment) * self.eval_term(term.right, assignment)

        if isinstance(term, PowTerm):
            return self.eval_term(term.base, assignment) ** term.exponent

        raise ValueError(f"Unsupported term node: {term}")


    def eval_atom(self, atom: Atom, assignment: dict[str, int]) -> bool:
        if isinstance(atom, PredicateAtom):
            value = self.eval_term(atom.term, assignment)

            if atom.name == "Even":
                return value % 2 == 0

            if atom.name == "Odd":
                return value % 2 == 1

            if atom.name == "Prime":
                return self.is_prime(value)

        if isinstance(atom, CompareAtom):
            left = self.eval_term(atom.left, assignment)
            right = self.eval_term(atom.right, assignment)

            if atom.op == ">":
                return left > right

            if atom.op == ">=":
                return left >= right

            if atom.op == "<":
                return left < right

            if atom.op == "<=":
                return left <= right

            if atom.op == "=":
                return left == right

        raise ValueError(f"Unsupported atom node: {atom}")


    def eval_formula(self, formula: Formula, assignment: dict[str, int]):
        if isinstance(formula, ImplicationFormula):
            return (not self.eval_formula(formula.premise, assignment)) or self.eval_formula(
                formula.conclusion,
                assignment,
            )

        if isinstance(formula, AndFormula):
            return self.eval_formula(formula.left, assignment) and self.eval_formula(
                formula.right,
                assignment,
            )

        if isinstance(formula, OrFormula):
            return self.eval_formula(formula.left, assignment) or self.eval_formula(
                formula.right,
                assignment,
            )

        if isinstance(formula, NotFormula):
            return not self.eval_formula(formula.body, assignment)

        if isinstance(formula, ForallFormula):
            for scoped_assignment in self._enumerate_scoped_assignments(
                formula.variable_names,
                assignment,
            ):
                if not self.eval_formula(formula.body, scoped_assignment):
                    return False
            return True

        if isinstance(formula, ExistsFormula):
            for scoped_assignment in self._enumerate_scoped_assignments(
                formula.variable_names,
                assignment,
            ):
                if self.eval_formula(formula.body, scoped_assignment):
                    return True
            return False

        if isinstance(formula, ExistsUniqueFormula):
            matches = 0
            for scoped_assignment in self._enumerate_scoped_assignments(
                formula.variable_names,
                assignment,
            ):
                if self.eval_formula(formula.body, scoped_assignment):
                    matches += 1
                    if matches > 1:
                        return False
            return matches == 1

        if isinstance(formula, IffFormula):
            left_holds = self.eval_formula(formula.left, assignment)
            right_holds = self.eval_formula(formula.right, assignment)
            return left_holds == right_holds

        return self.eval_atom(formula, assignment)
    

    def enumerate_assignments(self,structured: StructuredTheorem, bound: int):
        variable_names = [variable.name for variable in structured.variables]

        if len(variable_names) == 0:
            return [{}]

        if len(variable_names) == 1:
            name = variable_names[0]
            return [{name: value} for value in range(bound + 1)]

        if len(variable_names) == 2:
            first, second = variable_names
            assignments: list[dict[str, int]] = []

            for x in range(bound + 1):
                for y in range(bound + 1):
                    assignments.append({first: x, second: y})

            return assignments

        raise ValueError("Counterexample validator currently supports at most two variables.")
    

    def is_prime(self, n: int):
        if n < 2:
            return False
        d = 2
        while d * d <= n:
            if n % d == 0:
                return False
            d += 1
        return True
    
    def check_candidate(
        self,
        structured: StructuredTheorem,
        candidate: CandidateCheckResult,
        bound: int = 20,
    ) -> CounterexampleCheckResult:
        try:
            if any(v.type not in {"Nat", "ℕ"} for v in structured.variables):
                raise ValueError("Bounded evaluator supports natural numbers only")
            original_formula = self.parse_structured_formula(structured)

            proposition = self.extract_candidate_proposition(candidate.lean_code)
            candidate_formula = self.parse_candidate_formula(proposition)

            assignments = self.enumerate_assignments(structured, bound)

            original_holds, candidate_holds, witness_assignment = self.compare_formulas(
                original_formula,
                candidate_formula,
                assignments,
            )

            if original_holds != candidate_holds:
                return CounterexampleCheckResult(
                    candidate_id=candidate.candidate_id,
                    tested=True,
                    passed=False,
                    reason="Found bounded semantic disagreement.",
                    witness=CounterexampleWitness(
                        assignment=witness_assignment or {},
                        original_holds=original_holds,
                        candidate_holds=candidate_holds,
                    ),
                    checked_domain=structured.domain,
                    search_bound=bound,
                )

            return CounterexampleCheckResult(
                candidate_id=candidate.candidate_id,
                tested=True,
                passed=True,
                reason="No disagreement found within bounded search.",
                witness=None,
                checked_domain=structured.domain,
                search_bound=bound,
            )

        except ValueError as exc:
            return CounterexampleCheckResult(
                candidate_id=candidate.candidate_id,
                tested=False,
                passed=False,
                reason=str(exc),
                witness=None,
                checked_domain=structured.domain,
                search_bound=bound,
            )


    def extract_candidate_proposition(self, lean_code: str) -> str:
        marker = " : "
        end_marker = " := by"

        start = lean_code.find(marker)
        end = lean_code.find(end_marker)

        if start == -1 or end == -1 or end <= start:
            raise ValueError(f"Could not extract proposition from candidate:\n{lean_code}")

        return lean_code[start + len(marker):end].strip()
    
    def strip_leading_quantifiers(self, proposition: str) -> tuple[str | None, str]:
        proposition = proposition.strip()
        quantifier: str | None = None

        while (
            proposition.startswith("∃! ")
            or proposition.startswith("exists_unique ")
            or proposition.startswith("∀ ")
            or proposition.startswith("forall ")
            or proposition.startswith("∃ ")
            or proposition.startswith("exists ")
        ):
            if proposition.startswith("∃! ") or proposition.startswith("exists_unique "):
                quantifier = "exists_unique"
            elif proposition.startswith("∃ ") or proposition.startswith("exists "):
                quantifier = "exists"
            else:
                quantifier = "forall"
            _, _, rest = proposition.partition(",")
            if not rest:
                raise ValueError(f"Could not strip quantified proposition: {proposition}")
            proposition = rest.strip()

        return quantifier, proposition

    def _wrap_quantified_formula(
        self,
        formula: Formula,
        quantifier: str,
        variable_names: tuple[str, ...],
    ) -> Formula:
        if quantifier == "forall":
            return ForallFormula(variable_names=variable_names, body=formula)
        if quantifier == "exists":
            return ExistsFormula(variable_names=variable_names, body=formula)
        if quantifier == "exists_unique":
            return ExistsUniqueFormula(variable_names=variable_names, body=formula)
        raise ValueError(f"Unsupported quantifier: {quantifier}")

    def compare_formulas(
        self,
        original_formula: Formula,
        candidate_formula: Formula,
        assignments: list[dict[str, int]],
    ) -> tuple[bool, bool, dict[str, int] | None]:
        if (
            isinstance(original_formula, ForallFormula)
            and isinstance(candidate_formula, ForallFormula)
            and len(original_formula.variable_names) == len(candidate_formula.variable_names)
            and assignments
            and set(assignments[0])
            == set(original_formula.variable_names)
        ):
            left, right = original_formula.variable_names, candidate_formula.variable_names
            if not self._is_closed_formula(original_formula) or not self._is_closed_formula(candidate_formula):
                raise ValueError("Free identifier in quantified statement")
            for env in assignments:
                mapped = {b: env[a] for a, b in zip(left, right)}
                lhs = self.eval_formula(original_formula.body, env)
                rhs = self.eval_formula(candidate_formula.body, mapped)
                if lhs != rhs:
                    return lhs, rhs, env
            return True, True, None
        original_is_closed = self._is_closed_formula(original_formula)
        candidate_is_closed = self._is_closed_formula(candidate_formula)

        if original_is_closed and candidate_is_closed:
            original_holds = self.eval_formula(original_formula, {})
            candidate_holds = self.eval_formula(candidate_formula, {})
            return original_holds, candidate_holds, {} if original_holds != candidate_holds else None

        for assignment in assignments:
            original_holds = self.eval_formula(original_formula, assignment)
            candidate_holds = self.eval_formula(candidate_formula, assignment)
            if original_holds != candidate_holds:
                return original_holds, candidate_holds, assignment

        return True, True, None

    def _split_leading_quantifier(
        self,
        proposition: str,
    ) -> tuple[str, tuple[str, ...], str] | None:
        proposition = proposition.strip()
        quantifier: str | None = None
        remainder = proposition

        if proposition.startswith("∃! "):
            quantifier = "exists_unique"
            remainder = proposition[len("∃! ") :]
        elif proposition.startswith("exists_unique "):
            quantifier = "exists_unique"
            remainder = proposition[len("exists_unique ") :]
        elif proposition.startswith("∃ "):
            quantifier = "exists"
            remainder = proposition[len("∃ ") :]
        elif proposition.startswith("exists "):
            quantifier = "exists"
            remainder = proposition[len("exists ") :]
        elif proposition.startswith("∀ "):
            quantifier = "forall"
            remainder = proposition[len("∀ ") :]
        elif proposition.startswith("forall "):
            quantifier = "forall"
            remainder = proposition[len("forall ") :]

        if quantifier is None:
            return None

        binder, separator, body = remainder.partition(",")
        if not separator:
            raise ValueError(f"Could not parse quantified proposition: {proposition}")

        return quantifier, self._parse_binder_names(binder), body.strip()

    def _parse_binder_names(self, binder: str) -> tuple[str, ...]:
        return tuple(parse_binders(binder))

    def _enumerate_scoped_assignments(
        self,
        variable_names: tuple[str, ...],
        base_assignment: dict[str, int],
        bound: int = 20,
    ) -> list[dict[str, int]]:
        assignments = [dict(base_assignment)]
        for variable_name in variable_names:
            next_assignments: list[dict[str, int]] = []
            for assignment in assignments:
                for value in range(bound + 1):
                    updated = dict(assignment)
                    updated[variable_name] = value
                    next_assignments.append(updated)
            assignments = next_assignments
        return assignments

    def _is_closed_formula(self, formula: Formula, bound_vars: set[str] | None = None) -> bool:
        if bound_vars is None:
            bound_vars = set()

        if isinstance(formula, PredicateAtom):
            return self._term_is_closed(formula.term, bound_vars)

        if isinstance(formula, CompareAtom):
            return self._term_is_closed(formula.left, bound_vars) and self._term_is_closed(
                formula.right,
                bound_vars,
            )

        if isinstance(formula, ImplicationFormula):
            return self._is_closed_formula(formula.premise, bound_vars) and self._is_closed_formula(
                formula.conclusion,
                bound_vars,
            )

        if isinstance(formula, AndFormula) or isinstance(formula, OrFormula) or isinstance(formula, IffFormula):
            return self._is_closed_formula(formula.left, bound_vars) and self._is_closed_formula(
                formula.right,
                bound_vars,
            )

        if isinstance(formula, NotFormula):
            return self._is_closed_formula(formula.body, bound_vars)

        if isinstance(formula, ForallFormula) or isinstance(formula, ExistsFormula) or isinstance(formula, ExistsUniqueFormula):
            next_bound = set(bound_vars)
            next_bound.update(formula.variable_names)
            return self._is_closed_formula(formula.body, next_bound)

        return False

    def _term_is_closed(self, term: Term, bound_vars: set[str]) -> bool:
        if isinstance(term, VarTerm):
            return term.name in bound_vars
        if isinstance(term, ConstTerm):
            return True
        if isinstance(term, AddTerm) or isinstance(term, MulTerm):
            return self._term_is_closed(term.left, bound_vars) and self._term_is_closed(
                term.right,
                bound_vars,
            )
        if isinstance(term, PowTerm):
            return self._term_is_closed(term.base, bound_vars)
        return False
