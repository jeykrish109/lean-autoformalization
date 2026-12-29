from pathlib import Path

from app.services.hybrid_ranking import judge_pool, score_pool
from app.services.hybrid import DirectGenerator, pool
from app.services.semantic_ranking import rerank

from app.models.schemas import FormalizeRequest, FormalizeResponse
from app.services.candidate_generator import CandidateGenerator
from app.services.counterexample_validator import CounterexampleValidator
from app.services.lean_validator import LeanValidator
from app.services.ranking import CandidateRanker
from app.services.retriever import Retriever
from app.services.semantic_validator import SemanticValidator
from app.services.pipeline_timing import PipelineTimingTracker
from app.services.candidate_dedup import group_candidates


class Formalizer:
    def __init__(self) -> None:
        import torch
        from transformers import AutoModelForCausalLM, AutoTokenizer
        model_name = "Qwen/Qwen2.5-1.5B-Instruct"

        self.tokenizer = AutoTokenizer.from_pretrained(model_name)
        self.model = AutoModelForCausalLM.from_pretrained(
            model_name,
            torch_dtype="auto",
            device_map="auto",
        )
        print("Model device:", self.model.device)
        print("Model dtype:", self.model.dtype)
        print("Device map:", getattr(self.model, "hf_device_map", None))
        print("MPS available:", torch.backends.mps.is_available())

        repo_root = Path(__file__).resolve().parents[3]
        workspace_dir = repo_root / "lean-sandbox" / "projects"

        self.candidate_generator = CandidateGenerator(self.tokenizer, self.model)
        self.retriever = Retriever()
        self.lean_validator = LeanValidator(workspace_dir, use_batching=True)
        self.semantic_validator = SemanticValidator(self.tokenizer, self.model)
        self.counterexample_validator = CounterexampleValidator()
        self.ranker = CandidateRanker()

    def formalize(self, payload: FormalizeRequest) -> FormalizeResponse:

        timing_tracker = PipelineTimingTracker()
        sampling_log = []
        hybrid = payload.sampling_mode == "hybrid"
        direct_output = direct_issue = origins = None

        with timing_tracker.measure_stage("structure_extraction_ms"):
            structured = self.candidate_generator.extract_structure(
                payload.theorem
            )

        with timing_tracker.measure_stage("retrieval_ms"):
            retrieved_context = self.retriever.retrieve(
                payload.theorem,
                structured,
                k=5,
            )

        with timing_tracker.measure_stage("candidate_generation_ms"):
            candidate_strings = self.candidate_generator.generate(
                payload.theorem,
                structured,
                retrieved_context,
                k=8,
                sampling_mode="fast" if hybrid else payload.sampling_mode,
                sampling_log=sampling_log,
            )

        if hybrid:
            with timing_tracker.measure_stage("direct_generation_ms"):
                direct_output = DirectGenerator(self.tokenizer, self.model).generate(payload.theorem)
            sampling_log[0] = sampling_log[0].model_copy(update={
                "mode": "hybrid", "requested_candidates": 1, "max_new_tokens": 256,
                "reason": "Fast structured search plus one direct few-shot statement",
            })

        with timing_tracker.measure_stage("deduplication_ms"):
            if hybrid:
                candidate_strings, source_groups, origins, direct_issue = pool(
                    candidate_strings, direct_output
                )
            else:
                candidate_strings, source_groups = group_candidates(
                    candidate_strings, merge_alpha=True
                )

        with timing_tracker.measure_stage("lean_validation_ms"):
            checked_candidates = self.lean_validator.validate_candidates(
                structured,
                candidate_strings,
            )

        with timing_tracker.measure_stage("counterexample_testing_ms"):
            counterexample_checks = (
                self.counterexample_validator.check_candidates(
                    structured,
                    checked_candidates,
                )
            )

        with timing_tracker.measure_stage("candidate_filtering_ms"):
            rejected_ids = {
                result.candidate_id
                for result in counterexample_checks
                if result.tested and not result.passed
            }

            # Skip incompatible or conflicting pairs for costly Lean comparisons only.
            # Every candidate still reaches ranking, including extraction conflicts.
            equivalence_candidates = [
                candidate
                for candidate in checked_candidates
                if candidate.candidate_id not in rejected_ids
                and self.ranker.eligible(candidate)
            ]


        with timing_tracker.measure_stage("equivalence_checking_ms"):
            if len(equivalence_candidates) >= 2:
                equivalence_checks = (
                    self.lean_validator.check_equivalence_pairs(
                        equivalence_candidates
                    )
                )
            else:
                equivalence_checks = []

        with timing_tracker.measure_stage("clustering_ms"):
            equivalence_clusters = (
                self.lean_validator.build_equivalence_clusters(
                    checked_candidates,
                    equivalence_checks,
                )
            )

            cluster_lookup = (
                self.lean_validator.build_cluster_lookup(
                    equivalence_clusters
                )
            )

            checked_candidates = (
                self.lean_validator.attach_cluster_metadata(
                    checked_candidates,
                    cluster_lookup,
                )
            )

        with timing_tracker.measure_stage("semantic_extraction_ms"):
            original_semantic_schema = (
                self.semantic_validator.extract_original_schema(
                    payload.theorem,
                    structured,
                )
            )


        with timing_tracker.measure_stage("ranking_ms"):
            if hybrid:
                checked_candidates = score_pool(
                    checked_candidates, counterexample_checks, origins, payload.theorem
                )
            else:
                checked_candidates = self.ranker.rerank_candidates(
                    checked_candidates, counterexample_checks
                )

            best_candidate = self.ranker.select_best(
                checked_candidates
            )

        initial_id = best_candidate.candidate_id if best_candidate else None
        if hybrid:
            ranked, evidence, selection_reason = judge_pool(
                checked_candidates, origins, self.semantic_validator,
                timing_tracker, payload.theorem, original_semantic_schema,
            )
        else:
            ranked, evidence, selection_reason = rerank(
                checked_candidates, counterexample_checks, self.semantic_validator,
                timing_tracker, payload.theorem, original_semantic_schema, payload.sampling_mode,
            )
        checked_candidates = ranked
        best_candidate = self.ranker.select_best(ranked)
        selected = next((e for e in evidence if best_candidate is not None
                         and e.candidate_id == best_candidate.candidate_id), None)
        return FormalizeResponse(
            initial_candidate_id=initial_id,
            eligible_count=sum(self.ranker.eligible(c) for c in ranked),
            semantic_evidence=evidence,
            selection_reason=selection_reason,
            structured=structured,
            best_candidate=best_candidate,
            candidates=checked_candidates,
            semantic_match_score=selected.similarity if selected else None,
            semantic_match_reason=selected.comparison if selected else None,
            backtranslation=selected.backtranslation if selected else None,
            original_semantic_schema=original_semantic_schema,
            backtranslation_semantic_schema=selected.schema_result if selected else None,
            semantic_label=selected.label if selected else None,
            semantic_judge_reason=selected.reason if selected else None,
            equivalence_checks=equivalence_checks,
            equivalence_clusters=equivalence_clusters,
            counterexample_checks=counterexample_checks,
            timings=timing_tracker.get_timings(),
            candidate_origins=origins,
            direct_output=direct_output,
            direct_issue=direct_issue,
            candidate_sources={f"cand{i}": group for i, group in enumerate(source_groups, 1)},
            sampling_decision=(sampling_log[0] if sampling_log else None),
        )