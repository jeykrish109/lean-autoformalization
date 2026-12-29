from pydantic import BaseModel, Field
from typing import Literal


class VerificationRequest(BaseModel):
    code: str = Field(..., description="Lean source code to verify.")
    filename: str = Field(
        default="TmpProof.lean",
        pattern=r"^[A-Za-z0-9_][A-Za-z0-9_.-]*\.lean$",
        description="Target Lean filename inside the sandbox project.",
    )


class VerificationResponse(BaseModel):
    success: bool
    exit_code: int
    stdout: str
    stderr: str

class TranslationRequest(BaseModel):
    theorem: str = Field(..., description = "Natural language theorem statement")
    proof_sketch: str | None = Field(
        default = None,
        description="Optional hint on to prove it."
    )

class TranslationResponse(BaseModel):
    lean_code: str

class ProveResponse(BaseModel):
    lean_code: str
    success: bool
    exit_code: int
    stdout: str
    stderr: str

class FormalVariable(BaseModel):
    name: str
    type: str


class FormalHypothesis(BaseModel):
    name: str
    statement: str


class StructuredTheorem(BaseModel):
    domain: str
    variables: list[FormalVariable]
    quantifiers: list[str]
    hypotheses: list[FormalHypothesis]
    conclusion: str


class FormalizeRequest(BaseModel):
    theorem: str

    sampling_mode: Literal["fast", "adaptive", "full", "hybrid"] = Field(
        default="full",
        description="Candidate generation sampling strategy.",
    )

class CandidateCheckResult(BaseModel):
    candidate_id: str
    lean_code: str
    timed_out: bool = False
    compiles: bool
    stdout: str
    stderr: str
    score: int
    parse_ok: bool
    typecheck_ok: bool
    uses_sorry: bool
    uses_admit: bool
    uses_axiom: bool
    has_trivial_assumption: bool
    domain_matches_expected: bool
    rejection_reasons: list[str]
    soft_warnings: list[str] = Field(default_factory=list)
    ranking_points: dict[str, int] = Field(default_factory=dict)
    equivalence_cluster_id: str | None = None
    equivalence_cluster_size: int | None = None


class SemanticSchema(BaseModel):
    objects: list[str]
    variable_types: list[str]
    quantifiers: list[str]
    assumptions: list[str]
    conclusion: str
    implication_direction: str | None = None
    has_biconditional: bool = False
    has_negation: bool = False
    has_disjunction: bool = False
    has_conjunction: bool = False
    nested_quantifiers: list[str] = []

class CandidateEquivalenceResult(BaseModel):
    candidate_a: str
    candidate_b: str
    forward_proved: bool
    backward_proved: bool
    equivalent: bool
    stdout: str
    stderr: str
    relation: str

class CandidateCluster(BaseModel):
    cluster_id: str
    members: list[str]
    size: int



class CounterexampleWitness(BaseModel):
    assignment: dict[str, int | bool | str]
    original_holds: bool
    candidate_holds: bool

class CounterexampleCheckResult(BaseModel):
    candidate_id: str
    tested: bool
    passed: bool
    reason: str | None = None
    witness: CounterexampleWitness | None = None
    checked_domain: str | None = None
    search_bound: int | None = None

class SamplingDecision(BaseModel):
    mode: Literal["fast", "adaptive", "full", "hybrid"]
    requested_candidates: int
    max_new_tokens: int
    complexity_score: int
    reason: str

class SemanticEvidence(BaseModel):
    candidate_id: str
    base_score: int
    backtranslation: str | None = None
    schema_result: SemanticSchema | None = None
    similarity: float | None = None
    comparison: str | None = None
    label: str | None = None
    reason: str | None = None
    issue: str | None = None
    adjustment: int = 0


class FormalizeResponse(BaseModel):
    initial_candidate_id: str | None = None
    eligible_count: int = 0
    semantic_evidence: list[SemanticEvidence] = Field(default_factory=list)
    selection_reason: str = ""

    structured: StructuredTheorem
    best_candidate: CandidateCheckResult | None
    candidates: list[CandidateCheckResult]
    semantic_match_score: float | None = None
    semantic_match_reason: str | None = None
    backtranslation: str | None = None
    original_semantic_schema: SemanticSchema | None = None
    backtranslation_semantic_schema: SemanticSchema | None = None
    semantic_label: str | None = None
    semantic_judge_reason: str | None = None
    equivalence_checks: list[CandidateEquivalenceResult] | None = None
    equivalence_clusters: list[CandidateCluster] | None = None
    counterexample_checks: list[CounterexampleCheckResult] | None = None
    timings: dict[str, float] | None = None
    candidate_origins: dict[str, list[str]] | None = None
    direct_output: str | None = None
    direct_issue: str | None = None
    candidate_sources: dict[str, list[int]] | None = None
    sampling_decision: SamplingDecision | None = None


