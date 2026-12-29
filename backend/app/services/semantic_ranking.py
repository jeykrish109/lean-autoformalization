"""Bounded, paired semantic comparisons after hard validation."""
from app.models.schemas import SemanticEvidence
from app.services.ranking import CandidateRanker

# Integer points on top of the existing compiler and cluster score.
LABEL_POINTS = {"Equivalent": 8, "Stronger": -6, "Weaker": -6,
                "Contradictory": -12, "TypeMismatch": -12, "Ambiguous": 0}


def collect(validator, timer, text, original, candidate, can_skip, *, judge_first=False):
    evidence = SemanticEvidence(candidate_id=candidate.candidate_id, base_score=candidate.score)
    def judge():
        with timer.measure_stage("semantic_judging_ms"):
            label, reason = validator.judge_equivalence(text, evidence.backtranslation)
            if label not in LABEL_POINTS:
                raise ValueError("Unexpected judge label")
            evidence.label, evidence.reason = label, reason

    stage = "backtranslation"
    try:
        with timer.measure_stage("backtranslation_ms"):
            evidence.backtranslation = validator.backtranslate(candidate.lean_code)
            if not evidence.backtranslation or not evidence.backtranslation.strip():
                raise ValueError("Empty backtranslation")
        if judge_first:
            stage = "semantic_judging"
            judge()
        stage = "backtranslation_schema"
        with timer.measure_stage("backtranslation_schema_ms"):
            evidence.schema_result = validator.extract_text_schema(evidence.backtranslation)
        stage = "semantic_comparison"
        with timer.measure_stage("semantic_comparison_ms"):
            score, evidence.comparison = validator.compare_schemas(original, evidence.schema_result)
            if not 0 <= score <= 1.000001:
                raise ValueError("Invalid similarity")
            evidence.similarity = min(1.0, score)
        if can_skip and evidence.similarity >= 0.95:
            evidence.reason = "Skipped optional judge: single eligible candidate, bounded check passed and high schema similarity."
            return evidence
        if not judge_first:
            stage = "semantic_judging"
            judge()
    except (ValueError, KeyError, IndexError, TypeError, AttributeError) as exc:
        # Parsing errors are local to optional evidence. Do not swallow runtime failures.
        evidence.issue = f"{stage}: {type(exc).__name__}"
        evidence.reason = "Optional semantic evidence unavailable"
    return evidence


def rerank(ranked, checks, validator, timer, text, original, mode):
    eligible = [c for c in ranked if CandidateRanker.eligible(c)]
    if not eligible:
        return ranked, [], "No eligible candidates"
    passed = {c.candidate_id for c in checks if c.tested and c.passed}
    skip = mode == "adaptive" and len(eligible) == 1 and eligible[0].candidate_id in passed
    # Bound the cost for future generators that produce more than three alternatives.
    shortlist = eligible[:3]
    if hasattr(validator, "warm_shortlist"):
        validator.warm_shortlist(text, shortlist, timer)
    evidence = [collect(validator, timer, text, original, c, skip) for c in shortlist]
    if len(shortlist) == 1:
        return ranked, evidence, "Only one eligible candidate"
    if any(e.issue or e.label is None or e.similarity is None for e in evidence):
        return ranked, evidence, "Incomplete paired evidence; kept original ranking"
    updated = []
    for c, e in zip(shortlist, evidence):
        e.adjustment = round(12 * (e.similarity - 0.5)) + LABEL_POINTS[e.label]
        updated.append(c.model_copy(update={"score": c.score + e.adjustment}))
    updated.sort(key=lambda c: c.score, reverse=True)
    ids = {c.candidate_id for c in shortlist}
    return (updated + [c for c in ranked if c.candidate_id not in ids], evidence,
            "Stable sort of eligible shortlist by base score, schema similarity and judge label")
