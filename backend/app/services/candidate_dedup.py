"""Conservative structural grouping for generated, single-declaration statements."""
import re
from dataclasses import fields, is_dataclass

from app.services.binders import PREFIX, parse_binders
from app.services.counterexample_validator import (
    CounterexampleValidator, VarTerm, ForallFormula, ExistsFormula, ExistsUniqueFormula,
)

HEADER = re.compile(
    r"import (Mathlib(?:\.\w+)*)\n\ntheorem cand(?:\d+|_fallback) : "
    r"([^\n]+) := by\n  sorry\s*"
)
QUANTIFIERS = (ForallFormula, ExistsFormula, ExistsUniqueFormula)


def freeze(node, scope=()):
    """Replace a bound variable with its distance from the innermost binder."""
    if isinstance(node, VarTerm):
        if node.name not in scope:
            raise ValueError("Free variable")
        return ("bound", scope.index(node.name))
    if isinstance(node, QUANTIFIERS):
        local = tuple(reversed(node.variable_names)) + scope
        return (type(node).__name__, len(node.variable_names), freeze(node.body, local))
    if is_dataclass(node):
        return (type(node).__name__, *(freeze(getattr(node, f.name), scope)
                                       for f in fields(node)))
    if isinstance(node, (str, int)):
        return node
    raise ValueError("Unsupported AST node")


def structural_key(code):
    """An immutable tuple is a hashable key. None means validate independently."""
    match = HEADER.fullmatch(code)
    if not match:
        return None
    module, prop = match.groups()
    try:
        # Preserve type and scope info lost by the evaluator's AST.
        rest = prop
        signature, names = [], []
        while prefix := PREFIX.match(rest):
            group = parse_binders(prefix[1])
            if any(t not in ("Nat", "Int", "Real", "Rat") for t in group.values()):
                return None
            if any(not re.fullmatch("[a-z]", n) or n in names for n in group):
                return None
            names.extend(group)
            signature.append(tuple(group.values()))
            rest = rest[prefix.end():]
        if not signature or not re.fullmatch(r"[A-Za-z0-9 ()+*^=<>→∧∨↔¬-]+", rest):
            return None
        # Keep exact operator spelling, parentheses and spacing as a second guard.
        # The bounded evaluator alone is not a complete Lean parser.
        guarded = re.sub(r"\b[a-z]\b", lambda m: f"#{names.index(m[0])}", rest)
        tree = CounterexampleValidator().parse_candidate_formula(prop)
        return module, tuple(signature), freeze(tree), guarded
    except (ValueError, KeyError, IndexError, RecursionError):
        return None


def group_candidates(codes, *, merge_alpha=False):
    """Return representatives and 1-based source positions in first-seen order."""
    groups = {}
    for position, code in enumerate(codes, 1):
        key = structural_key(code)
        if key is None:
            key = ("unmerged", position)
        elif not merge_alpha:
            # Legacy grouping for callers that require name-sensitive source IDs.
            rest = HEADER.fullmatch(code)[2]
            bindings = []
            while prefix := PREFIX.match(rest):
                bindings.append((rest.split()[0], tuple(parse_binders(prefix[1]))))
                rest = rest[prefix.end():]
            key = (key, tuple(bindings))
        groups.setdefault(key, []).append(position)
    sources = list(groups.values())
    return [codes[group[0] - 1] for group in sources], sources
