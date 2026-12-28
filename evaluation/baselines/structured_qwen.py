import sys

from pathlib import Path
from dataclasses import dataclass
from time import perf_counter

ROOT = Path(__file__).resolve().parents[2]

sys.path.insert(0, str(ROOT / "backend"))

from app.services.candidate_generator import CandidateGenerator

@dataclass(frozen=True)
class StructuredGenerationResult:
    theorem: str
    structured: dict | None
    lean_code: str | None
    extraction_ms: float
    rendering_ms: float
    generation_ms: float
    error: str | None



class StructuredQwenBaseline:

    def __init__(self, tokenizer, model):

        self.generator = CandidateGenerator(
            tokenizer,
            model,
        )

    def generate(
        self,
        theorem: str,
    ) -> StructuredGenerationResult:

        start = perf_counter()

        structured = None
        extraction_ms = 0.0
        rendering_ms = 0.0

        try:
            structured = self.generator.extract_structure(
                theorem
            )

            extraction_ms = (
                perf_counter() - start
            ) * 1000

            render_start = perf_counter()

            state = self.generator._seed_state(
                structured
            )

            lean_code = self.generator._render_candidate(
                structured,
                state,
                "generated",
            )

            rendering_ms = (
                perf_counter() - render_start
            ) * 1000

            total_ms = (
                perf_counter() - start
            ) * 1000

            return StructuredGenerationResult(
                theorem=theorem,
                structured=structured.model_dump(),
                lean_code=lean_code,
                extraction_ms=round(extraction_ms, 3),
                rendering_ms=round(rendering_ms, 3),
                generation_ms=round(total_ms, 3),
                error=None,
            )

        except Exception as exc:

            total_ms = (
                perf_counter() - start
            ) * 1000

            return StructuredGenerationResult(
                theorem=theorem,
                structured=(
                    structured.model_dump()
                    if structured is not None
                    else None
                ),
                lean_code=None,
                extraction_ms=round(
                    extraction_ms if structured is not None
                    else total_ms, 3
                ),
                rendering_ms=round(
                    total_ms - extraction_ms
                    if structured is not None
                    else 0.0, 3
                ),
                generation_ms=round(total_ms, 3),
                error=str(exc),
            )