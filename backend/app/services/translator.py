from app.models.schemas import TranslationRequest, TranslationResponse

class Translator:
    def translate(self, payload: TranslationRequest):
        prompt =  self.build_prompt(payload)
        code = """import Mathlib

theorem generated_example (n : Nat) : n + 0 = n := by
  simp
"""

        return TranslationResponse(lean_code=code)

    def build_prompt(self, payload: TranslationRequest):
        sketch = payload.proof_sketch or "No proof sketch provided"
        return f"""Translate the following natural-language theorem into Lean 4 using Mathlib.

Rules:
- Return only valid Lean code.
- Do not use markdown code fences.
- Include import Mathlib.
- State one theorem.
- Prefer a short proof using standard Mathlib lemmas or tactics.

Theorem:
{payload.theorem}

Proof sketch:
{sketch}
""".strip()