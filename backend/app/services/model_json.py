"""Read model JSON without evaluating code or filling in missing assertions."""
import json
import re


def decode_model_json(text: str, expected=dict):
    start = text.find("[" if expected is list else "{")
    if start < 0:
        raise ValueError("Missing model JSON")
    decoder = json.JSONDecoder()
    source = text[start:]
    # Remove trailing commas outside quoted strings only.
    cleaned = re.sub(r'"(?:\\.|[^"\\])*"|,(?=\s*[}\]])',
                     lambda m: "" if m[0] == "," else m[0], source)
    try:
        value, _ = decoder.raw_decode(cleaned)
    except json.JSONDecodeError:
        if expected is not list:
            raise
        # A token limit can cut off the last sample. Keep complete objects only.
        value = []
        suffix = cleaned[1:].lstrip()
        while suffix.startswith("{"):
            try:
                item, end = decoder.raw_decode(suffix)
            except json.JSONDecodeError:
                break
            value.append(item)
            suffix = suffix[end:].lstrip()
            if not suffix.startswith(","):
                break
            suffix = suffix[1:].lstrip()
        if not value:
            raise
    if not isinstance(value, expected):
        raise ValueError("Unexpected JSON shape")
    return value


def parse_judgment(text: str):
    obj = decode_model_json(text)
    label, reason = obj.get("label"), obj.get("reason")
    if label not in ("Equivalent", "Stronger", "Weaker", "Contradictory", "TypeMismatch", "Ambiguous"):
        raise ValueError("Unsupported semantic label")
    if not isinstance(reason, str) or not reason.strip():
        raise ValueError("Missing judgment reason")
    return label, reason
