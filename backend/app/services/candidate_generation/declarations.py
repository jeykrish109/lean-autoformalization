"""Recover simple, explicit numeric declarations in universal statements."""
import re

from app.models.schemas import StructuredTheorem
from app.services.candidate_generation.divisibility import normalize_divisibility
from app.services.candidate_generation.domain_repair import preserve_domain
from app.services.candidate_generation.quantifier_repair import normalize_quantifiers
from app.services.candidate_generation.hypothesis_repair import recover_hypothesis
from app.services.candidate_generation.connectives import normalize_connectives

_TYPES = {"ℕ": "Nat", "ℤ": "Int", "ℝ": "Real", "ℚ": "Rat"}
_DECL = re.compile(r"([a-z][A-Za-z0-9_]*)\s*:\s*(Nat|Int|Real|Rat|ℕ|ℤ|ℝ|ℚ)")


def recover_declarations(s: StructuredTheorem) -> StructuredTheorem:
    # A flat hypothesis list does not establish scope for nested quantifiers.
    if s.quantifiers != ["forall"]:
        return s
    known = {v.name: _TYPES.get(v.type, v.type) for v in s.variables}
    if len(known) != len(s.variables):
        return s
    data = s.model_dump()
    keep = []
    for h in data["hypotheses"]:
        match = _DECL.fullmatch(h["statement"].strip())
        if not match:
            keep.append(h)
            continue
        name, raw_type = match.groups()
        typ = _TYPES.get(raw_type, raw_type)
        if name in known:
            if known[name] != typ:
                return s
        else:
            known[name] = typ
            data["variables"].append({"name": name, "type": typ})
    if len(keep) == len(s.hypotheses):
        return s
    data["hypotheses"] = keep
    return StructuredTheorem.model_validate(data)


def finalize_structure(
    text: str,
    s: StructuredTheorem,
) -> StructuredTheorem:

    s = recover_declarations(s)
    s = preserve_domain(text, s)
    s = normalize_quantifiers(text, s)
    s = recover_hypothesis(text, s)
    s = normalize_divisibility(text, s)
    s = normalize_connectives(text, s)

    return s