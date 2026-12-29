import logging
from contextlib import contextmanager
from time import perf_counter
from typing import Iterator


class PipelineTimingTracker:

    def __init__(self) -> None:
        self.stage_timings: dict[str, float] = {}
        self.pipeline_start_time = perf_counter()

    @contextmanager
    def measure_stage(self, stage_name: str) -> Iterator[None]:
        stage_start_time = perf_counter()
        logging.getLogger(__name__).info(f"[START] {stage_name}")

        try:
            yield
        finally:
            elapsed_ms = (perf_counter() - stage_start_time) * 1000

            self.stage_timings[stage_name] = (
                self.stage_timings.get(stage_name, 0.0)
                + elapsed_ms
            )

            logging.getLogger(__name__).info(
                f"[END] {stage_name}: {elapsed_ms:.2f} ms"
            )

    def get_timings(self) -> dict[str, float]:
        total_elapsed_ms = (
            perf_counter() - self.pipeline_start_time
        ) * 1000

        return {
            **{
                stage: round(duration, 3)
                for stage, duration in self.stage_timings.items()
            },
            "total_ms": round(total_elapsed_ms, 3),
        }