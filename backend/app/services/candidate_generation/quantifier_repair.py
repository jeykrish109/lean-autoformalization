"""Conservative repairs for a small grammar of quantified numeric claims."""
import re

from app.models.schemas import StructuredTheorem

_TYPES = {"natural number": ("Nat", "ℕ"), "integer": ("Int", "ℤ"),
          "rational number": ("Rat", "ℚ"), "real number": ("Real", "ℝ")}
_KIND = "(" + "|".join(_TYPES) + ")"
_NESTED = re.compile(
    rf"for (?:every|each) {_KIND} ([a-z]),? there exist \1s ([a-z]) and ([a-z]) such that "
    r"([a-z]) is (greater|less) than ([a-z]) and ([a-z]) is (greater|less) than ([a-z])"
)
_UNIQUE = re.compile(rf"(?:there exists a unique|there is a unique|there exists exactly one) {_KIND} (?:whose|such that|that) .+")
_INTERVAL = re.compile(rf"(?:some|there exists a) {_KIND} (?:lies|is) strictly between (\w+) and (\w+)")
_NUM = {word: str(i) for i, word in enumerate(
    "zero one two three four five six seven eight nine ten".split()
)}


def normalize_quantifiers(text: str, s: StructuredTheorem) -> StructuredTheorem:
    if s.hypotheses:
        return s
    sentence = " ".join(text.split()).removesuffix(".")
    sentence = sentence[:1].lower() + sentence[1:]
    body = s.conclusion.strip()

    def bind(kind, name, q, expr):
        return StructuredTheorem(
            domain=kind + "s", variables=[{"name": name, "type": _TYPES[kind][0]}],
            quantifiers=[q], hypotheses=[], conclusion=expr,
        )

    # English supplies every binder, relation and connective in this grammar.
    m = _NESTED.fullmatch(sentence)
    if m:
        kind, x, y, z, a, op, b, c, op2, d = m.groups()
        names = {x, y, z}
        if len(names) != 3 or not {a, b, c, d} <= names:
            return s
        sign = {"greater": ">", "less": "<"}
        symbol = _TYPES[kind][1]
        expr = f"∃ {y} : {symbol}, ∃ {z} : {symbol}, {a} {sign[op]} {b} ∧ {c} {sign[op2]} {d}"
        return bind(kind, x, "forall", expr)

    if s.quantifiers not in (["exists"], ["exists_unique"]):
        return s
    m = _UNIQUE.fullmatch(sentence)
    if m and len(s.variables) == 1:
        kind = m[1]
        typ, symbol = _TYPES[kind]
        v = s.variables[0]
        if v.type not in (typ, symbol) or not re.fullmatch("[a-z]", v.name):
            return s
        expr = re.sub(rf"^(?:{typ}|{symbol})\s*,\s*", "", body)
        if not re.search(rf"\b{v.name}\b", expr) or re.search(r"[∀∃,:]|\\|\b(?:forall|exists)\b", expr):
            return s
        return bind(kind, v.name, "exists_unique", expr)

    m = _INTERVAL.fullmatch(sentence)
    if m and not s.variables and s.quantifiers == ["exists"]:
        kind, lo, hi = m.groups()
        typ, symbol = _TYPES[kind]
        parts = re.fullmatch(rf"(?:{typ}|{symbol})\s*,\s*(\d+)\s*<\s*([a-z])\s*<\s*(\d+)", body)
        if parts and (parts[1], parts[3]) == (_NUM.get(lo, lo), _NUM.get(hi, hi)):
            v = parts[2]
            return bind(kind, v, "exists", f"{parts[1]} < {v} ∧ {v} < {parts[3]}")
    return s


