"""Direct Lean generation for hybrid mode. Keep the benchmark prompt frozen."""
import re

from app.services.candidate_dedup import group_candidates
from app.services.lean_import_resolver import LeanImportResolver

EXAMPLES = [
    ("Every integer plus one is greater than itself.",
     "∀ z : ℤ, z + 1 > z"),
    ("For every even natural number n, adding four to n gives an even number.",
     "∀ n : ℕ, Even n → Even (n + 4)"),
]


class DirectGenerator:
    def __init__(self, tokenizer, model):
        self.tokenizer = tokenizer
        self.model = model

    def build_messages(
        self,
        theorem: str,
    ) -> list[dict[str, str]]:

        system, user = [
            {
                "role": "system",
                "content": (
                    "Translate natural-language mathematical "
                    "statements into Lean 4 using Mathlib.\n"
                    "Return only Lean source code.\n"
                    "Include import Mathlib.\n"
                    "Declare exactly one theorem named generated.\n"
                    "Use explicit variable types and quantifiers.\n"
                    "Preserve all assumptions and conclusions.\n"
                    "Use := by sorry as the proof.\n"
                    "Do not attempt to prove the theorem.\n"
                    "Do not include explanations or markdown."
                ),
            },
            {
                "role": "user",
                "content": theorem,
            },
        ]

        messages = [system]
        for prompt, body in EXAMPLES:
            messages.extend([
                dict(role="user", content=prompt),
                dict(role="assistant", content="import Mathlib\n\ntheorem generated : "
                     + body + " := by\n  sorry"),
            ])
        return messages + [user]

    def generate(self, theorem):
        import torch

        prompt = self.tokenizer.apply_chat_template(
            self.build_messages(theorem), tokenize=False, add_generation_prompt=True
        )
        inputs = self.tokenizer([prompt], return_tensors="pt").to(self.model.device)
        with torch.inference_mode():
            ids = self.model.generate(
                **inputs, max_new_tokens=256, do_sample=False,
                pad_token_id=self.tokenizer.eos_token_id,
            )
        return self.tokenizer.decode(
            ids[0][inputs.input_ids.shape[1]:], skip_special_tokens=True
        ).strip()


def direct_candidate(raw):
    """Accept one statement in the demonstrated format. Never splice in a proof."""
    code = raw.strip()
    fence = re.fullmatch(r"```(?:lean4|lean)?\s*(.*?)\s*```", code, re.S | re.I)
    if fence:
        code = fence[1].strip()
    match = re.fullmatch(
        r"import\s+Mathlib\s+theorem\s+generated\s*:\s*(.+?)\s*:=\s*by\s+sorry",
        code, re.S,
    )
    if not match:
        raise ValueError("Expected one Mathlib theorem named generated with a sorry placeholder")
    prop = " ".join(match[1].split())
    if (not prop or any(s in prop for s in (":=", "--", "/-", "-/"))
            or not re.fullmatch(r"[\w ,.:()'⁻¹²³+*/^=<>→∧∨↔¬≤≥≠∣∀∃!%-]+", prop)
            or re.search(r"\b(?:by|sorry|admit|axiom|theorem|def|import|unsafe|cand\d+)\b", prop)):
        raise ValueError("Unsupported direct proposition syntax")
    imports = LeanImportResolver().render_import(prop)
    return f"{imports}\n\ntheorem cand1 : {prop} := by\n  sorry"


def pool(structured_codes, raw):
    """Put direct first for stable ties. Keep 1-based source IDs through both merges."""
    codes = list(structured_codes)
    origins = ["structured"] * len(codes)
    issue = None
    try:
        direct = direct_candidate(raw)
    except ValueError as exc:
        issue = str(exc)
    else:
        codes.insert(0, direct)
        origins.insert(0, "fewshot")

    # Also merge identical unsupported ASTs if only generated declaration names differ.
    exact = {}
    for pos, code in enumerate(codes, 1):
        key = re.sub(r"(?m)^theorem cand(?:\d+|_fallback) : ", "theorem cand1 : ", code, count=1)
        exact.setdefault(key, []).append(pos)
    buckets = list(exact.values())
    reps, groups = group_candidates(list(exact), merge_alpha=True)
    sources = [sorted(i for j in g for i in buckets[j-1]) for g in groups]
    reps = [re.sub(r"(?m)^theorem cand1 : ", f"theorem cand{i} : ", code, count=1)
            for i, code in enumerate(reps, 1)]
    provenance = {f"cand{i}": list(dict.fromkeys(origins[j-1] for j in g))
                  for i, g in enumerate(sources, 1)}
    return reps, sources, provenance, issue
