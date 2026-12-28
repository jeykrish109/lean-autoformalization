import re
import torch

from dataclasses import dataclass
from time import perf_counter


@dataclass(frozen=True)
class RawGenerationResult:
    theorem: str
    lean_code: str
    raw_output: str
    generation_ms: float
    input_tokens: int
    output_tokens: int

class RawQwenBaseline:

    def __init__(self, tokenizer, model):
        self.tokenizer = tokenizer
        self.model = model

    def build_messages(
        self,
        theorem: str,
    ) -> list[dict[str, str]]:

        return [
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

    def clean_output(self, output: str) -> str:

        output = output.strip()

        match = re.fullmatch(
            r"```(?:lean4|lean)?\s*(.*?)\s*```",
            output,
            flags=re.DOTALL | re.IGNORECASE,
        )

        if match:
            return match.group(1).strip()

        return output

    @torch.inference_mode()
    def generate(
        self,
        theorem: str,
    ) -> RawGenerationResult:

        start = perf_counter()

        messages = self.build_messages(theorem)

        prompt = self.tokenizer.apply_chat_template(
            messages,
            tokenize=False,
            add_generation_prompt=True,
        )

        model_inputs = self.tokenizer(
            [prompt],
            return_tensors="pt",
        ).to(self.model.device)

        input_tokens = model_inputs.input_ids.shape[1]

        generated_ids = self.model.generate(
            **model_inputs,
            max_new_tokens=256,
            do_sample=False,
            pad_token_id=self.tokenizer.eos_token_id,
        )

        output_ids = generated_ids[0][input_tokens:]

        raw_output = self.tokenizer.decode(
            output_ids,
            skip_special_tokens=True,
        ).strip()

        lean_code = self.clean_output(raw_output)

        elapsed_ms = (perf_counter() - start) * 1000

        return RawGenerationResult(
            theorem=theorem,
            lean_code=lean_code,
            raw_output=raw_output,
            generation_ms=round(elapsed_ms, 3),
            input_tokens=input_tokens,
            output_tokens=len(output_ids),
        )