"""Hybrid-only policy. The extracted schema is a hypothesis, even for direct candidates."""
import re

from app.services.binders import PREFIX, parse_binders
from app.services.lean_validator import DOMAIN_MISMATCH
from app.services.ranking import CandidateRanker
from app.services.semantic_ranking import LABEL_POINTS, collect


SCHEMA_WEIGHT = 2  # evaluation/benchmarks/calibrate_schema.py


def explicit_domain_points(text, code):
    """A conservative cue for a single numeric domain and a leading typed binder."""
    domains = set()
    for name, pattern in (
        ("Nat", r"\b(?:naturals?|natural numbers?)\b|ℕ"),
        ("Int", r"\bintegers?\b|ℤ"),
        ("Real", r"\breals?\b|ℝ"),
        ("Rat", r"\brationals?\b|ℚ"),
    ):
        if re.search(pattern, text, re.I):
            domains.add(name)
    if len(domains) != 1:
        return 0
    prop = code.partition(" : ")[2].partition(" := by")[0]
    prefix = PREFIX.match(prop)
    if not prefix:
        return 0
    try:
        actual = set(parse_binders(prefix[1]).values())
    except ValueError:
        return 0
    if len(actual) != 1 or not actual <= {"Nat", "Int", "Rat", "Real"}:
        return 0
    return 5 if actual == domains else -5


def score_pool(candidates, checks, origins, text):
    """Called on validator results before the legacy counterexample veto and penalty."""
    conflicts = {r.candidate_id for r in checks if r.tested and not r.passed}
    ranked = []
    for c in candidates:
        hard = [reason for reason in c.rejection_reasons if reason != DOMAIN_MISMATCH]
        warnings = []
        points = {}
        if not c.domain_matches_expected:
            warnings.append(DOMAIN_MISMATCH)
            points["extracted_domain"] = -2
        if c.candidate_id in conflicts:
            warnings.append("Bounded disagreement with extracted structure")
            points["bounded_disagreement"] = -3
        points["explicit_domain"] = explicit_domain_points(text, c.lean_code)
        sources = set(origins.get(c.candidate_id, []))
        points["source_agreement"] = 2 if sources == {"fewshot", "structured"} else 0
        points["cluster"] = min(2, max(0, (c.equivalence_cluster_size or 1) - 1))
        # Recompute so neither the old -25 domain penalty nor binder spelling biases ranking.
        points["compiler"] = 100 if c.compiles else -100
        points["hard_failures"] = -25 * len(hard)
        ranked.append(c.model_copy(update={
            "rejection_reasons": hard, "soft_warnings": warnings,
            "ranking_points": points, "score": sum(points.values()),
        }))
    return sorted(ranked, key=lambda c: (CandidateRanker.eligible(c), c.score), reverse=True)


def judge_pool(ranked, origins, validator, timer, text, original):
    eligible = [c for c in ranked if CandidateRanker.eligible(c)]
    if not eligible:
        return ranked, [], "No eligible candidates"
    # Guarantee a direct candidate a hearing even with many structured variants.
    shortlist = eligible[:3]
    direct = next((c for c in eligible if "fewshot" in origins.get(c.candidate_id, [])), None)
    if direct is not None and direct not in shortlist:
        shortlist[-1] = direct
    if hasattr(validator, "warm_shortlist"):
        validator.warm_shortlist(text, shortlist, timer)
    evidence, updated = [], []
    for c in shortlist:
        e = collect(validator, timer, text, original, c, False, judge_first=True)
        evidence.append(e)
        # Judge against English independently. The schema comparison uses extraction.
        judge = LABEL_POINTS.get(e.label, 0)
        schema = 0 if e.similarity is None else round(SCHEMA_WEIGHT * (e.similarity - 0.5))
        e.adjustment = judge + schema
        updated.append(c.model_copy(update={
            "score": c.score + e.adjustment,
            "ranking_points": {**c.ranking_points, "english_judge": judge, "schema": schema},
        }))
    updated.sort(key=lambda c: c.score, reverse=True)
    ids = {c.candidate_id for c in shortlist}
    reason = "Hybrid shortlist ranked by English judge, domain cues, source support and soft extraction checks"
    if any(e.issue for e in evidence):
        reason += ". Some optional evidence unavailable"
    return updated + [c for c in ranked if c.candidate_id not in ids], evidence, reason
