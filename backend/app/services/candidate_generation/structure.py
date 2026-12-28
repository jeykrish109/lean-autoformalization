from app.services.model_json import decode_model_json
from app.services.diversity import interleave
from itertools import combinations, permutations
from app.models.schemas import SamplingDecision
from app.services.candidate_generation.declarations import finalize_structure
from app.models.schemas import StructuredTheorem
from app.services.candidate_generation.sampling_policy import (
    SamplingPolicy,
    SamplingMode,
)


class CandidateStructureMixin:
    def extract_structure(self, theorem_text: str) -> StructuredTheorem:
        messages = [
            {
                "role": "system",
                "content": (
                    "Convert English mathematical statements into structured formal JSON for Lean theorem generation. "
                    "Return only valid JSON with no markdown fences and no explanation.\n\n"
                    "Use exactly this schema:\n"
                    '{"domain":"string","variables":[{"name":"string","type":"string"}],'
                    '"quantifiers":["string"],"hypotheses":[{"name":"string","statement":"string"}],'
                    '"conclusion":"string"}\n\n'
                    "Follow these guidelines:\n"
                    "1. Variables must be actual mathematical variables only, such as n, m, x, y.\n"
                    "2. Types must be Lean-friendly type names such as Nat, Int, Real, Rat, Prop.\n"
                    "3. Do not create variables for concepts like square, parity, divisibility, or evenness.\n"
                    "4. Hypotheses must be symbolic mathematical statements, not English sentences.\n"
                    "5. The conclusion must be a symbolic mathematical statement, not an English sentence.\n"
                    "6. Use Lean-style expressions when possible, such as Even n, n ^ 2, n > 0, m ∣ n.\n"
                    "7. Quantifiers should be values like forall or exists, or similar.\n"
                    "8. If the theorem says 'every even natural number has an even square', the variable should be n of type Nat, "
                    "the hypothesis should be Even n, and the conclusion should be Even (n ^ 2).\n"
                    "9. For universal statements like 'every even natural number ...' or 'every prime natural number ...', "
                    "encode the property modifying the object, such as Even n or Prime n, as a hypothesis rather than dropping it.\n"
                    "10. If the statement is a concrete fact like '2 is even' or '3 is prime', do not invent variables or quantifiers; "
                    "use empty variables, empty quantifiers, empty hypotheses, and put the full symbolic fact in the conclusion, such as 'Even 2' or 'Prime 3'.\n"
                    "11. If the theorem is existential, such as 'There exists a natural number greater than 10 that is even', "
                    "use quantifiers ['exists'], keep hypotheses empty unless the English is explicitly conditional, and put the witness body "
                    "in the conclusion, such as 'n > 10 ∧ Even n'.\n"
                    "12. Output only the JSON object."
                ),
            },
            {"role": "user", "content": f"Statement: {theorem_text}"},
        ]

        for attempt in range(2):
            raw_text = self._generate_structure_text(messages, 256 if attempt == 0 else 384)
            try:
                obj = decode_model_json(self._clean_json_text(raw_text))
                if not isinstance(obj.get("conclusion"), str) or not obj["conclusion"].strip():
                    raise ValueError("Missing conclusion")
                data = self._coerce_structured_payload(obj)
                parsed = StructuredTheorem.model_validate(data)
                break
            except (ValueError, KeyError, TypeError, AttributeError) as exc:
                if attempt:
                    raise ValueError("Invalid required structure after two attempts") from exc
                print("[STRUCTURE RETRY] Invalid model output", flush=True)
                messages[0]["content"] += " Return a single compact complete JSON object. Double-quote keys and strings."

        structured = self._normalize_structured_theorem(parsed)
        repaired = self._apply_text_guided_repairs(theorem_text, structured)
        return finalize_structure(theorem_text, repaired)

    def _generate_structure_text(self, messages, budget):
        text = self.tokenizer.apply_chat_template(messages, tokenize=False, add_generation_prompt=True)
        inputs = self.tokenizer([text], return_tensors="pt").to(self.model.device)
        ids = self.model.generate(**inputs, max_new_tokens=budget, do_sample=False)
        return self.tokenizer.decode(ids[0][len(inputs.input_ids[0]):], skip_special_tokens=True).strip()

    def generate(
        self,
        theorem_text: str,
        structured: StructuredTheorem,
        retrieved_context: list[str],
        k: int,
        sampling_mode: SamplingMode = "full",
        sampling_log: list[SamplingDecision] | None = None,
    ) -> list[str]:

        generated_structures = self.extract_structure_candidates(
            theorem_text,
            num_candidates=3,
            base_structure=structured,
            sampling_mode=sampling_mode,
            sampling_log=sampling_log,
        )
        candidate_counter = 0
        structured_candidates: list[StructuredTheorem] = []
        seen_structures: set[str] = set()

        for candidate in [structured, *generated_structures]:
            key = self._structured_semantic_key(candidate)
            if key in seen_structures:
                continue
            seen_structures.add(key)
            structured_candidates.append(candidate)

        beams = []
        for proposal in structured_candidates[:3]:
            beam = self._beam_search_candidates(
                proposal, retrieved_context, max(2, k), start_index=candidate_counter,
            )
            beams.append(beam)
            candidate_counter += len(beam)
        return interleave(beams, k)

    def build_candidates(self,structured: StructuredTheorem,) -> list[str]:
        state = self._seed_state(structured)
        return [self._render_candidate(structured, state, "cand_fallback")]

    def extract_multiple_structures(
        self,
        theorem_text: str,
        num_candidates: int = 4,
        max_new_tokens: int = 512,
    ) -> list[StructuredTheorem]:
        messages = [
            {
                "role": "system",
                "content": (
                    "Convert an English mathematical statement into multiple plausible structured formalizations. "
                    "Return only valid JSON with no markdown fences and no explanation.\n\n"
                    "Return a JSON array of objects using exactly this schema:\n"
                    '[{"domain":"string","variables":[{"name":"string","type":"string"}],'
                    '"quantifiers":["string"],"hypotheses":[{"name":"string","statement":"string"}],'
                    '"conclusion":"string"}]\n\n'
                    "Rules:\n"
                    "1. Produce at most the requested number of candidates.\n"
                    "2. Every candidate must preserve the original theorem meaning.\n"
                    "3. Variables must be actual mathematical variables only.\n"
                    "4. Do not invent undeclared symbols.\n"
                    "5. Hypotheses and conclusion must be symbolic Lean-style statements.\n"
                    "6. Do not change forall to exists unless the English explicitly requires it.\n"
                    "7. For universal statements like 'every even natural number ...' or 'every prime natural number ...', encode the modifying property as a hypothesis rather than dropping it.\n"
                    "8. For concrete facts like '2 is even', do not invent variables or quantifiers; place the ground proposition directly in conclusion.\n"
                    "9. For existential theorems, keep hypotheses empty unless the English is explicitly conditional, and place the witness body in conclusion.\n"
                    "10. Vary decompositions while preserving every constraint. Try an equivalent definition of a predicate or a different grouping of the same premises. Never vary only variable names.\n"
                    "11. Return only the JSON array."
                ),
            },
            {"role": "user", "content": f"Statement: {theorem_text}\nMaximum candidates: {num_candidates}"},
        ]

        rendered = self.tokenizer.apply_chat_template(messages, tokenize=False, add_generation_prompt=True)
        model_inputs = self.tokenizer([rendered], return_tensors="pt").to(self.model.device)
        generated_ids = self.model.generate(
            **model_inputs,
            max_new_tokens=max_new_tokens,
            do_sample=True,
            temperature=0.8,
            top_p=0.95,
        )

        output_ids = generated_ids[0][len(model_inputs.input_ids[0]):]
        raw_text = self.tokenizer.decode(output_ids, skip_special_tokens=True).strip()
        json_text = self._clean_json_text(raw_text)
        data = decode_model_json(json_text, list)

        results: list[StructuredTheorem] = []
        for item in data:
            try:
                structured = self._apply_text_guided_repairs(
                    theorem_text,
                    self._normalize_structured_theorem(
                        StructuredTheorem.model_validate(self._coerce_structured_payload(item))
                    ),
                )

                structured = finalize_structure(
                    theorem_text, structured
                )
            except Exception:
                continue
            if self._is_structured_candidate_usable(structured):
                results.append(structured)

        return results[:num_candidates]

    def extract_structure_candidates(
        self,
        theorem_text: str,
        num_candidates: int,
        base_structure: StructuredTheorem | None = None,
        sampling_mode: SamplingMode = "full",
        sampling_log: list[SamplingDecision] | None = None,
    ) -> list[StructuredTheorem]:

        base = (
            base_structure
            if base_structure is not None
            else self.extract_structure(theorem_text)
        )
        structured_candidates: list[StructuredTheorem] = []
        seen: set[str] = set()

        def add_candidate(candidate: StructuredTheorem) -> None:
            if not self._is_structured_candidate_usable(candidate):
                return
            if not self._passes_text_consistency_checks(theorem_text, candidate):
                return
            key = self._structured_semantic_key(candidate)
            if key in seen:
                return
            seen.add(key)
            structured_candidates.append(candidate)

        add_candidate(base)

        policy = SamplingPolicy()

        usable = self._is_structured_candidate_usable(base)

        consistent = self._passes_text_consistency_checks(
            theorem_text,
            base,
        )

        budget = policy.select_budget(
            mode=sampling_mode,
            structured=base,
            usable=usable,
            consistent=consistent,
        )

        if sampling_log is not None:
            sampling_log.append(
                SamplingDecision(
                    mode=sampling_mode,
                    requested_candidates=budget.num_candidates,
                    max_new_tokens=budget.max_new_tokens,
                    complexity_score=policy.estimate_complexity(base),
                    reason=budget.reason,
                )
            )

        print(
            f"[SAMPLING] Mode: {sampling_mode} | "
            f"Candidates: {budget.num_candidates} | "
            f"Token budget: {budget.max_new_tokens} | "
            f"Reason: {budget.reason}",
            flush=True,
        )

        sampled_candidates: list[StructuredTheorem] = []

        if budget.num_candidates > 0:
            try:
                sampled_candidates = self.extract_multiple_structures(
                    theorem_text,
                    num_candidates=budget.num_candidates,
                    max_new_tokens=budget.max_new_tokens,
                )
            except (ValueError, TypeError, KeyError) as exc:
                print(
                    f"[SAMPLING ERROR] {exc}",
                    flush=True,
                )

        for structured in sampled_candidates:
            print("STRUCTURED CANDIDATE:")
            print(structured.model_dump())
            add_candidate(structured)

        expanded_candidates: list[StructuredTheorem] = []
        for structured in list(structured_candidates):
            expanded_candidates.extend(self._expand_structured_candidates(structured, limit=6))

        for structured in expanded_candidates:
            add_candidate(structured)

        # Prefer a new decomposition over a spelling or binder-name variant.
        from app.services.candidate_dedup import structural_key
        structured_candidates.sort(key=self._score_structured_candidate, reverse=True)
        unique, repeated, signatures = [], [], set()
        for proposal in [base, *structured_candidates]:
            code = self.build_candidates(proposal)[0]
            signature = structural_key(code) or self._structured_semantic_key(proposal)
            if proposal is not base:
                (repeated if signature in signatures else unique).append(proposal)
            signatures.add(signature)
        structured_candidates = unique + repeated
        return structured_candidates[: max(num_candidates, 1)]

    def _score_structured_candidate(self, structured: StructuredTheorem):
        score = 0.0
        if structured.variables:
            score += 8.0
        if structured.quantifiers:
            score += 6.0
        if structured.conclusion.strip():
            score += 12.0
        if structured.hypotheses:
            score += 8.0
        if all(variable.type in {"Nat", "Int", "Real", "Rat", "Prop"} for variable in structured.variables):
            score += 6.0

        declared_names = {variable.name for variable in structured.variables}
        used_names: set[str] = set()
        for hypothesis in structured.hypotheses:
            used_names.update(self._extract_statement_identifiers(hypothesis.statement))
        used_names.update(self._extract_statement_identifiers(structured.conclusion))

        if used_names.issubset(declared_names):
            score += 12.0
        else:
            score -= 30.0

        if structured.quantifiers and all(
            self._canonicalize_quantifier_name(q) in {"forall", "exists", "exists_unique"}
            for q in structured.quantifiers
        ):
            score += 5.0

        return score

    def _expand_structured_candidates(
        self,
        base: StructuredTheorem,
        limit: int,
    ) -> list[StructuredTheorem]:
        variants: list[StructuredTheorem] = []
        seen: set[str] = set()

        def add_variant(candidate: StructuredTheorem) -> None:
            if not self._is_structured_candidate_usable(candidate):
                return
            key = self._structured_semantic_key(candidate)
            if key in seen:
                return
            seen.add(key)
            variants.append(candidate)

        normalized_base = StructuredTheorem.model_validate(
            {
                "domain": base.domain.lower(),
                "variables": [
                    {"name": variable.name.strip(), "type": self._canonicalize_type_name(variable.type)}
                    for variable in base.variables
                ],
                "quantifiers": [self._canonicalize_quantifier_name(quantifier) for quantifier in base.quantifiers],
                "hypotheses": [
                    {
                        "name": self._normalize_hypothesis_name(hypothesis.name, hypothesis.statement),
                        "statement": self._normalize_symbolic_statement(hypothesis.statement),
                    }
                    for hypothesis in base.hypotheses
                ],
                "conclusion": self._normalize_symbolic_statement(base.conclusion),
            }
        )
        add_variant(normalized_base)

        if len(base.hypotheses) > 1:
            reordered = StructuredTheorem.model_validate(
                {
                    "domain": normalized_base.domain,
                    "variables": [variable.model_dump() for variable in normalized_base.variables],
                    "quantifiers": list(normalized_base.quantifiers),
                    "hypotheses": [
                        hypothesis.model_dump()
                        for hypothesis in sorted(normalized_base.hypotheses, key=lambda hypothesis: hypothesis.statement)
                    ],
                    "conclusion": normalized_base.conclusion,
                }
            )
            add_variant(reordered)

        cleaned_names = StructuredTheorem.model_validate(
            {
                "domain": normalized_base.domain,
                "variables": [variable.model_dump() for variable in normalized_base.variables],
                "quantifiers": list(normalized_base.quantifiers),
                "hypotheses": [
                    {"name": f"h{index + 1}", "statement": hypothesis.statement}
                    for index, hypothesis in enumerate(normalized_base.hypotheses)
                ],
                "conclusion": normalized_base.conclusion,
            }
        )
        add_variant(cleaned_names)

        if 1 < len(normalized_base.hypotheses) <= 4:
            for ordering in permutations(normalized_base.hypotheses):
                candidate = StructuredTheorem.model_validate(
                    {
                        "domain": normalized_base.domain,
                        "variables": [variable.model_dump() for variable in normalized_base.variables],
                        "quantifiers": list(normalized_base.quantifiers),
                        "hypotheses": [hypothesis.model_dump() for hypothesis in ordering],
                        "conclusion": normalized_base.conclusion,
                    }
                )
                add_variant(candidate)

        return variants[:limit]
