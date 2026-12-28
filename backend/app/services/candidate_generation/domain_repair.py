"""Recover the numeric domain of a single universally quantified subject."""
import re

from app.models.schemas import StructuredTheorem

_NAMES = {"natural": "Nat", "integer": "Int", "real": "Real", "rational": "Rat"}
_SYMBOLS = {"ℕ": "Nat", "ℤ": "Int", "ℝ": "Real", "ℚ": "Rat"}
_TYPES = set(_NAMES.values()) | set(_SYMBOLS)
_SUBJECT = re.compile(
    r"^(?:for\s+)?(?:every|each|any|all)\s+(?:(?:odd|even|positive|negative)\s+)*"
    r"(?:(natural|real|rational)\s+numbers?|(integer)s?)\b", re.I
)
_INLINE = re.compile(
    r"(?:∀|forall\b)\s*([a-z]\w*)\s*(?:∈|:)\s*"
    r"(Nat|Int|Real|Rat|ℕ|ℤ|ℝ|ℚ)\s*,\s*(.+)", re.S
)


def preserve_domain(text: str, s: StructuredTheorem) -> StructuredTheorem:
    match = _SUBJECT.match(text.strip())
    if not match or s.quantifiers != ["forall"] or len(s.variables) > 1:
        return s
    target = _NAMES[(match[1] or match[2]).lower()]
    mentioned = {_NAMES[t.lower().rstrip("s")] for t in re.findall(
        r"\b(?:natural|integers?|real|rational)\b", text, re.I
    )}
    mentioned.update(_SYMBOLS[c] for c in text if c in _SYMBOLS)
    if mentioned != {target} or re.search(r"\b(?:exists?|some|there|another)\b", text, re.I):
        return s

    data = s.model_dump()
    body = s.conclusion.strip()
    if not s.variables:
        binder = _INLINE.fullmatch(body)
        if not binder or s.hypotheses:
            return s
        name, _, body = binder.groups()
        if not re.search(rf"\b{re.escape(name)}\b", body):
            return s
        data["variables"] = [{"name": name, "type": target}]
        data["conclusion"] = body
    else:
        v = s.variables[0]
        if v.type not in _TYPES or _SYMBOLS.get(v.type, v.type) == target:
            return s
        data["variables"][0]["type"] = target

    for expr in [body, *(h.statement for h in s.hypotheses)]:
        if re.search(r"[∀∃:ℕℤℝℚ]|\b(?:forall|exists|Nat|Int|Real|Rat)\b", expr):
            return s
    data["domain"] = target
    return StructuredTheorem.model_validate(data)
