from dataclasses import dataclass, replace
from itertools import combinations, permutations
from app.services.lean_import_resolver import LeanImportResolver
from app.models.schemas import StructuredTheorem


@dataclass(frozen=True)
class BeamState:
    phase_index: int = 0
    quantifier_style: str = "unicode"
    type_style: str = "unicode"
    binder_style: str = "separate"
    arrow_style: str = "unicode"
    hypothesis_order: tuple[int, ...] = ()
    wrap_terms: bool = False
    score: float = 0.0
    hypothesis_subset: tuple[int, ...] = ()
    conclusion_type: str = "original"
    quantifier_choice: tuple[str, ...] = ()


class CandidateBeamMixin:
    def _normalize_type(self, type_name: str):
        mapping = {
            "Nat": "ℕ",
            "Int": "ℤ",
            "Real": "ℝ",
            "Rat": "ℚ",
        }
        return mapping.get(type_name, type_name)

    def _beam_search_candidates(
        self,
        structured: StructuredTheorem,
        retrieved_context: list[str],
        k: int,
        start_index: int = 0,
    ):
        beam_width = max(8, k * 3)
        beam: list[BeamState] = [self._seed_state(structured)]
        phases = self._beam_phases()

        for phase_index, phase_name in enumerate(phases):
            expanded: list[BeamState] = []
            for state in beam:
                working_state = replace(state, phase_index=phase_index)
                expanded.extend(
                    self._expand_state(
                        working_state,
                        phase_name,
                        structured,
                        retrieved_context,
                    )
                )

            expanded.sort(key=lambda item: item.score, reverse=True)
            beam = expanded[:beam_width]

        candidates: list[str] = []
        seen: set[str] = set()

        for state in beam:
            theorem_name = f"cand{start_index + len(candidates) + 1}"
            rendered = self._render_candidate(structured, state, theorem_name)
            dedupe_key = self._canonicalize_rendered_candidate(structured, state)
            if dedupe_key in seen:
                continue
            seen.add(dedupe_key)
            candidates.append(rendered)

        if not candidates:
            return self.build_candidates(structured)

        return candidates[:k]

    def _beam_phases(self) -> list[str]:
        return [
            "quantifier_choice",
            "hypothesis_subset",
            "conclusion_type",
            "quantifier_style",
            "type_style",
            "binder_style",
            "hypothesis_order",
            "arrow_style",
            "wrap_terms",
        ]

    def _seed_state(self, structured: StructuredTheorem) -> BeamState:
        default_order = tuple(range(len(structured.hypotheses)))
        default_subset = tuple(range(len(structured.hypotheses)))
        default_quantifiers = tuple(structured.quantifiers) if structured.quantifiers else ("forall",)
        state = BeamState(
            hypothesis_order=default_order,
            hypothesis_subset=default_subset,
            quantifier_choice=default_quantifiers,
        )
        return replace(state, score=self._score_state(state, structured, []))

    def _expand_state(
        self,
        state: BeamState,
        phase_name: str,
        structured: StructuredTheorem,
        retrieved_context: list[str],
    ) -> list[BeamState]:
        candidates: list[BeamState] = []

        if phase_name == "quantifier_style":
            options = ["unicode", "ascii"]
            for value in options:
                next_state = replace(state, quantifier_style=value)
                candidates.append(replace(next_state, score=self._score_state(next_state, structured, retrieved_context)))
            return candidates

        if phase_name == "type_style":
            options = ["unicode", "lean"]
            for value in options:
                next_state = replace(state, type_style=value)
                candidates.append(replace(next_state, score=self._score_state(next_state, structured, retrieved_context)))
            return candidates

        if phase_name == "binder_style":
            options = ["separate", "grouped"]
            for value in options:
                next_state = replace(state, binder_style=value)
                candidates.append(replace(next_state, score=self._score_state(next_state, structured, retrieved_context)))
            return candidates

        if phase_name == "hypothesis_order":
            for ordering in self._hypothesis_order_options(structured):
                next_state = replace(state, hypothesis_order=ordering)
                candidates.append(replace(next_state, score=self._score_state(next_state, structured, retrieved_context)))
            return candidates

        if phase_name == "arrow_style":
            options = ["unicode", "ascii"]
            for value in options:
                next_state = replace(state, arrow_style=value)
                candidates.append(replace(next_state, score=self._score_state(next_state, structured, retrieved_context)))
            return candidates

        if phase_name == "wrap_terms":
            options = [False, True]
            for value in options:
                next_state = replace(state, wrap_terms=value)
                candidates.append(replace(next_state, score=self._score_state(next_state, structured, retrieved_context)))
            return candidates

        if phase_name == "hypothesis_subset":
            for subset in self._hypothesis_subset_options(structured):
                next_state = replace(state, hypothesis_subset=subset)
                candidates.append(replace(next_state, score=self._score_state(next_state, structured, retrieved_context)))
            return candidates

        if phase_name == "conclusion_type":
            for variant in self._conclusion_type_options(structured):
                next_state = replace(state, conclusion_type=variant)
                candidates.append(replace(next_state, score=self._score_state(next_state, structured, retrieved_context)))
            return candidates

        if phase_name == "quantifier_choice":
            for choice in self._quantifier_choice_options(structured):
                next_state = replace(state, quantifier_choice=choice)
                candidates.append(replace(next_state, score=self._score_state(next_state, structured, retrieved_context)))
            return candidates

        return [state]

    def _hypothesis_order_options(self, structured: StructuredTheorem) -> list[tuple[int, ...]]:
        count = len(structured.hypotheses)
        default_order = tuple(range(count))

        if count <= 1:
            return [default_order]

        if count <= 4:
            return list(permutations(range(count)))

        reverse_order = tuple(reversed(range(count)))
        return [default_order, reverse_order]

    def _score_state(
        self,
        state: BeamState,
        structured: StructuredTheorem,
        retrieved_context: list[str],
    ) -> float:
        score = 0.0
        expected_quantifiers = tuple(q.lower() for q in structured.quantifiers) or ("forall",)
        hypothesis_count = len(structured.hypotheses)
        selected_count = len(state.hypothesis_subset)

        if state.quantifier_choice == expected_quantifiers:
            score += 30.0
        else:
            score -= 25.0

        if hypothesis_count == 0:
            score += 8.0
        else:
            coverage = selected_count / hypothesis_count
            score += 35.0 * coverage
            if selected_count == 0:
                score -= 40.0
            elif selected_count < hypothesis_count:
                score -= 12.0

        default_order = tuple(range(hypothesis_count))
        if state.hypothesis_order == default_order:
            score += 2.0

        if state.conclusion_type == "original":
            score += 30.0
        elif state.conclusion_type == "normalized":
            score += 18.0
        elif state.conclusion_type == "wrapped":
            score += 4.0
        else:
            score -= 15.0

        if state.quantifier_style == "unicode":
            score += 0.25
        if state.type_style == "unicode":
            score += 0.25
        if state.arrow_style == "unicode":
            score += 0.25
        if state.binder_style == "separate":
            score += 0.1
        if not state.wrap_terms:
            score += 0.1

        context_text = "\n".join(retrieved_context)
        if context_text:
            if state.quantifier_style == "unicode" and "∀" in context_text:
                score += 0.15
            if state.type_style == "unicode" and any(sym in context_text for sym in ["ℕ", "ℤ", "ℝ", "ℚ"]):
                score += 0.15
            if state.arrow_style == "unicode" and "→" in context_text:
                score += 0.1

        return score

    def _render_candidate(self, structured: StructuredTheorem, state: BeamState, theorem_name: str) -> str:

        binder = self._render_binder(structured, state)

        proposition = self._render_proposition(
            structured,
            state,
        )

        quantifier_word = (
            state.quantifier_choice[0]
            if state.quantifier_choice
            else "forall"
        )

        if not structured.variables or not structured.quantifiers:
            statement = proposition

        else:
            if state.quantifier_style == "unicode":
                quantifier = {
                    "forall": "∀",
                    "exists": "∃",
                    "exists_unique": "∃!",
                }.get(quantifier_word, quantifier_word)

            else:
                quantifier = quantifier_word

            statement = f"{quantifier} {binder}, {proposition}"

        resolver = LeanImportResolver()
        import_statement = resolver.render_import(statement)

        return f"""{import_statement}

theorem {theorem_name} : {statement} := by
  sorry"""

    def _render_binder(self, structured: StructuredTheorem, state: BeamState,) -> str:
        groups: list[tuple[list[str], str]] = []

        for variable in structured.variables:
            typ = self._render_type(
                variable.type,
                state.type_style,
            )

            if (
                state.binder_style == "grouped"
                and groups
                and groups[-1][1] == typ
            ):
                groups[-1][0].append(variable.name)
            else:
                groups.append(([variable.name], typ))

        parts = [
            f"{' '.join(names)} : {typ}"
            for names, typ in groups
        ]

        if len(parts) == 1:
            return parts[0]

        return " ".join(f"({part})" for part in parts)

    def _render_type(self, type_name: str, type_style: str) -> str:
        if type_style == "lean":
            return type_name
        return self._normalize_type(type_name)

    def _render_proposition(self, structured: StructuredTheorem, state: BeamState):
        selected_hypotheses = [
            structured.hypotheses[index].statement
            for index in state.hypothesis_order
            if index in state.hypothesis_subset
        ]
        selected_hypotheses = [self._wrap_if_needed(statement, state.wrap_terms) for statement in selected_hypotheses]
        conclusion = self._render_conclusion_type(structured.conclusion, state)

        primary_quantifier = state.quantifier_choice[0] if state.quantifier_choice else "forall"
        if primary_quantifier in {"exists", "exists_unique"}:
            parts = [part for part in selected_hypotheses + [conclusion] if part.strip()]
            return " ∧ ".join(parts)

        parts = selected_hypotheses + [conclusion]
        arrow = " → " if state.arrow_style == "unicode" else " -> "
        return arrow.join(parts)

    def _hypothesis_subset_options(
        self,
        structured: StructuredTheorem,
    ) -> list[tuple[int, ...]]:

        return [
            tuple(range(len(structured.hypotheses)))
        ]

    def _conclusion_type_options(self, structured: StructuredTheorem) -> list[str]:
        variants = ["original", "normalized"]
        if structured.conclusion.startswith("(") and structured.conclusion.endswith(")"):
            variants.append("unwrapped")
        else:
            variants.append("wrapped")
        return list(dict.fromkeys(variants))

    def _quantifier_choice_options(
        self,
        structured: StructuredTheorem,
    ):
        if structured.quantifiers:
            base = tuple(
                q.lower()
                for q in structured.quantifiers
            )
        else:
            base = ("forall",)

        return [base]

    def _render_conclusion_type(self, conclusion: str, state: BeamState) -> str:
        if state.conclusion_type == "normalized":
            return self._normalize_statement_spacing(conclusion)
        if state.conclusion_type == "wrapped":
            return conclusion if conclusion.startswith("(") and conclusion.endswith(")") else f"({conclusion})"
        if state.conclusion_type == "unwrapped" and conclusion.startswith("(") and conclusion.endswith(")"):
            return conclusion[1:-1].strip()
        return conclusion

    def _wrap_if_needed(self, text: str, wrap_terms: bool) -> str:
        if not wrap_terms:
            return text
        if text.startswith("(") and text.endswith(")"):
            return text
        return f"({text})"
