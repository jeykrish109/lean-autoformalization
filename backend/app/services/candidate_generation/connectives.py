"""Translate a closed set of complete English clauses. Abstain otherwise."""
import re
from app.models.schemas import StructuredTheorem

_DOMAINS = {"natural number": "Nat", "integer": "Int", "rational number": "Rat", "real number": "Real"}
_KIND = "(" + "|".join(_DOMAINS) + ")"
_IFF = re.compile(rf"(?:a|an|every) {_KIND} is ([a-z]+) if and only if (it|its square) is ([a-z]+)")
_NO = re.compile(rf"no {_KIND} (.+)")
_NUM = {w: str(i) for i, w in enumerate("zero one two three four five six seven eight nine ten".split())}


def _atom(word, term, typ):
    if word in {"odd", "even"} and typ in {"Nat", "Int"}:
        return f"{word.title()} {term}"
    op = {"positive": ">", "negative": "<", "nonzero": "≠", "nonnegative": "≥",
          "nonpositive": "≤", "zero": "="}.get(word)
    return f"{term} {op} 0" if op else None


def normalize_connectives(text: str, s: StructuredTheorem) -> StructuredTheorem:
    text = " ".join(text.lower().split()).removesuffix(".")
    iff = _IFF.fullmatch(text)
    neg = _NO.fullmatch(text)
    if not (iff or neg):
        return s
    kind = (iff or neg)[1]
    typ = _DOMAINS[kind]
    x = "n" if typ == "Nat" else "z" if typ == "Int" else "x"
    if iff:
        lhs = _atom(iff[2], x, typ)
        rhs = _atom(iff[4], x if iff[3] == "it" else f"({x} ^ 2)", typ)
        if not lhs or not rhs:
            return s
        body = f"{lhs} ↔ {rhs}"
    else:
        both = re.fullmatch(r"is both ([a-z]+) and ([a-z]+)", neg[2])
        square = re.fullmatch(r"has square ([a-z]+|[0-9]+)", neg[2])
        if both:
            a, b = (_atom(w, x, typ) for w in both.groups())
            if not a or not b:
                return s
            body = f"¬ ({a} ∧ {b})"
        elif square:
            value = _NUM.get(square[1], square[1])
            if not value.isdecimal():
                return s
            body = f"¬ ({x} ^ 2 = {value})"
        else:
            return s
    return StructuredTheorem(domain=kind + "s", variables=[{"name": x, "type": typ}],
                             quantifiers=["forall"], hypotheses=[], conclusion=body)
