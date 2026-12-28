"""Normalize backtranslation evidence independently of the original statement."""
import re
from app.models.schemas import SemanticSchema

_PAIR = re.compile(
    r"(?:given any|for all|for any) natural numbers ([a-z]) and ([a-z]), "
    r"if both \1 and \2 are (odd|even), then their (product|sum) "
    r"\1 ([*+]) \2 is (?:also )?(odd|even)"
)
_NEST = re.compile(
    r"for every natural number ([a-z]), there exists a natural number ([a-z]) "
    r"such that \2 is (greater|less) than \1"
)


def normalize_backtranslation(text: str, schema: SemanticSchema) -> SemanticSchema:
    clean = text.lower().replace(r"\(", "").replace(r"\)", "").replace(r"\cdot", "*")
    clean = re.sub(r"\s+,", ",", " ".join(clean.split())).removesuffix(".").strip()
    pair = _PAIR.fullmatch(clean)
    if pair:
        a, b, prop, noun, op, result = pair.groups()
        if a != b and op == {"sum": "+", "product": "*"}[noun]:
            return SemanticSchema(objects=[a,b], variable_types=["nat","nat"], quantifiers=["forall"],
                assumptions=[f"{prop} {a}", f"{prop} {b}"], implication_direction="forward",
                conclusion=f"{result} ({a} {op} {b})")
    nested = _NEST.fullmatch(clean)
    if nested and nested[1] != nested[2]:
        x, y, relation = nested.groups()
        op = ">" if relation == "greater" else "<"
        return SemanticSchema(objects=[x], variable_types=["nat"], quantifiers=["forall"],
            assumptions=[], conclusion=f"∃ {y} : ℕ, {y} {op} {x}", nested_quantifiers=["exists"])
    return schema.model_copy(update={
        "assumptions": [v.strip().rstrip(",.;").strip() for v in schema.assumptions],
        "conclusion": schema.conclusion.strip().rstrip(",.;").strip(),
    })
