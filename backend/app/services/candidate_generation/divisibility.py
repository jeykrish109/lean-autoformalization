"""Normalize simple divisibility atoms after text-guided repairs."""
import re

from app.models.schemas import StructuredTheorem

_WORDS = dict(zip(
    "zero one two three four five six seven eight nine ten eleven twelve "
    "thirteen fourteen fifteen sixteen seventeen eighteen nineteen twenty".split(),
    map(str, range(21)),
))
_NUM = r"(?:[0-9]+|" + "|".join(_WORDS) + r")"
_BY = re.compile(r"\bdivisible\s+by\s+(" + _NUM + r")\b(?![.-]\w|\s*[+*/^−-])", re.I)


def normalize_divisibility(text: str, structured: StructuredTheorem) -> StructuredTheorem:
    if len(structured.variables) != 1:
        return structured
    var = structured.variables[0]
    if var.type not in {"Nat", "ℕ", "Int", "ℤ"} or not var.name.isidentifier():
        return structured
    n = re.escape(var.name)
    divisors = {_WORDS.get(s.lower(), s) for s in _BY.findall(text)}
    # Avoid guessing the direction if the source mixes the two relations.
    if not divisors or re.search(r"\bdivides?\b|\bdivisor\b|∣", text, re.I):
        return structured

    def atom(piece: str) -> str:
        s = piece.strip()
        m = re.fullmatch(
            rf"(?:Divides\s+([0-9]+)\s+{n}|Divides\s+{n}\s+([0-9]+)"
            rf"|DivisibleBy((?i:{_NUM}))\s+{n})", s
        )
        if not m:
            return piece
        value = next(v for v in m.groups() if v is not None)
        d = _WORDS.get(value.lower(), value)
        if d not in divisors:
            return piece
        return piece.replace(s, f"{d} ∣ {var.name}")

    def rewrite(expr: str) -> str:
        # Restrict rewrites to flat formulas. Preserve grouping and arithmetic.
        if any(c in expr for c in "()∀∃¬"):
            return expr
        return "".join(atom(p) for p in re.split(r"([∧∨→↔])", expr))

    hyps = [h.model_copy(update={"statement": rewrite(h.statement)})
            for h in structured.hypotheses]
    conclusion = rewrite(structured.conclusion)
    if conclusion != structured.conclusion and structured.quantifiers == ["forall"]:
        for h in hyps:
            prefix = h.statement.strip() + " → "
            if conclusion.startswith(prefix) and re.fullmatch(
                rf"[0-9]+ ∣ {n}", conclusion[len(prefix):]
            ):
                conclusion = conclusion[len(prefix):]
                break
    return structured.model_copy(update={"hypotheses": hyps, "conclusion": conclusion})
