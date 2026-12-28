"""Recover an explicit unary premise when extraction dropped all hypotheses."""
import re

from app.models.schemas import StructuredTheorem

_TYPES = {
    "natural number": ("Nat", "ℕ"), "integer": ("Int", "ℤ"),
    "real number": ("Real", "ℝ"), "rational number": ("Rat", "ℚ"),
}
_PREMISE = re.compile(
    r"if (?:a|an) (natural number|integer|real number|rational number)"
    r"(?: ([a-z]))? is (positive|negative|nonnegative|nonpositive|even|odd)"
    r",? then (it|[a-z]) .+", re.I
)
_FORMS = {
    "positive": "{} > 0", "negative": "{} < 0",
    "nonnegative": "{} ≥ 0", "nonpositive": "{} ≤ 0",
    "even": "Even {}", "odd": "Odd {}",
}


def recover_hypothesis(text: str, s: StructuredTheorem) -> StructuredTheorem:
    if s.hypotheses or len(s.variables) != 1 or s.quantifiers != ["forall"]:
        return s
    match = _PREMISE.fullmatch(" ".join(text.split()))
    if not match:
        return s
    noun, subject, prop, pronoun = match.groups()
    prop = prop.lower()
    v = s.variables[0]
    if v.type not in _TYPES[noun.lower()] or not re.fullmatch("[a-z]", v.name):
        return s
    if subject and subject != v.name:
        return s
    if pronoun.lower() != "it" and pronoun != v.name:
        return s
    if prop in ("even", "odd") and v.type not in ("Nat", "ℕ", "Int", "ℤ"):
        return s
    if re.search(r"→|->|↔|∀|∃", s.conclusion) or not re.search(rf"\b{v.name}\b", s.conclusion):
        return s
    data = s.model_dump()
    data["hypotheses"] = [{"name": "h1", "statement": _FORMS[prop].format(v.name)}]
    return StructuredTheorem.model_validate(data)
