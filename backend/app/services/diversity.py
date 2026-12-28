"""Reserve beam slots for distinct proposals before spending them on syntax."""
from itertools import zip_longest
from app.services.candidate_dedup import structural_key


def interleave(beams, limit):
    if limit <= 0:
        return []
    seen, selected, aliases = set(), [], []
    for batch in zip_longest(*beams):
        for code in batch:
            if not code:
                continue
            key = structural_key(code) or code.partition(" : ")[2] or code
            if key in seen:
                aliases.append(code)
            else:
                seen.add(key)
                selected.append(code)
    return (selected + aliases)[:limit]
