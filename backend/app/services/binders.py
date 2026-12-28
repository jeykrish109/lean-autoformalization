import re


ALIASES = {
    "ℕ": "Nat",
    "ℤ": "Int",
    "ℚ": "Rat",
    "ℝ": "Real",
}


PREFIX = re.compile(
    r"^(?:∀|forall|∃!|∃|exists_unique|exists)\s+([^,]+),\s*"
)


def parse_binders(text: str) -> dict[str, str]:
    text = text.strip()
    groups = [text]

    if text.startswith("("):
        if not re.fullmatch(r"(?:\([^()]+\)\s*)+", text):
            raise ValueError("Malformed typed binder group")

        groups = re.findall(r"\(([^()]+)\)", text)

    result = {}

    for group in groups:
        names, _, typ = group.partition(":")
        typ = typ.strip()

        if not names.split() or not re.fullmatch(r"\w+", typ):
            raise ValueError("Expected names and a simple type")

        for name in names.split():
            if not re.fullmatch(r"[^\W\d][\w']*", name):
                raise ValueError("Invalid bound variable")

            if name in result:
                raise ValueError("Duplicate bound variable")

            result[name] = ALIASES.get(typ, typ)

    return result