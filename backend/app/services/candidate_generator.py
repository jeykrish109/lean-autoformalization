from app.services.candidate_generation import (
    CandidateBeamMixin,
    CandidateSemanticsMixin,
    CandidateStructureMixin,
)


class CandidateGenerator(
    CandidateStructureMixin,
    CandidateBeamMixin,
    CandidateSemanticsMixin,
):
    def __init__(self, tokenizer, model) -> None:
        self.tokenizer = tokenizer
        self.model = model
