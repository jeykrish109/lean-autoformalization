from app.services.model_json import decode_model_json, parse_judgment
import json
import re
from dataclasses import dataclass
from itertools import permutations

from app.models.schemas import SemanticSchema, StructuredTheorem
from app.services.backtranslation_normalization import normalize_backtranslation


@dataclass(frozen=True)
class MatchPair:
    left: str
    right: str
    score: float


@dataclass(frozen=True)
class MatchingResult:
    pairs: list[MatchPair]
    unmatched_left: list[str]
    unmatched_right: list[str]
    normalized_score: float


class SemanticValidator:
    def __init__(self, tokenizer, model) -> None:
        self.tokenizer = tokenizer
        self.model = model

    def backtranslate(self, lean_code: str) -> str:
        messages = [
            {
                "role": "system",
                "content": (
                    "Translate a Lean theorem statement into concise, precise mathematical English. "
                    "Ignore imports, theorem name, and proof. Return only one English sentence."
                ),
            },
            {
                "role": "user",
                "content": lean_code,
            },
        ]

        rendered = self.tokenizer.apply_chat_template(
            messages,
            tokenize=False,
            add_generation_prompt=True,
        )

        model_inputs = self.tokenizer([rendered], return_tensors="pt").to(self.model.device)
        generated_ids = self.model.generate(
            **model_inputs,
            max_new_tokens=128,
            do_sample=False,
        )

        output_ids = generated_ids[0][len(model_inputs.input_ids[0]) :]
        return self.tokenizer.decode(output_ids, skip_special_tokens=True).strip()

    def extract_original_schema(
        self,
        theorem_text: str,
        structured: StructuredTheorem,
    ) -> SemanticSchema:
        del theorem_text
        schema = SemanticSchema(
            objects=[variable.name for variable in structured.variables],
            variable_types=[variable.type for variable in structured.variables],
            quantifiers=structured.quantifiers,
            assumptions=[hyp.statement for hyp in structured.hypotheses],
            conclusion=structured.conclusion,
            implication_direction="forward" if structured.hypotheses else None,
            has_biconditional="↔" in structured.conclusion,
            has_negation="¬" in " ".join([hyp.statement for hyp in structured.hypotheses] + [structured.conclusion]),
            has_disjunction="∨" in structured.conclusion,
            has_conjunction="∧" in structured.conclusion,
            nested_quantifiers=structured.quantifiers[1:],
        )
        return self.normalize_schema(schema)

    def extract_text_schema(self, text: str) -> SemanticSchema:
        rule_schema = self._extract_schema_by_rules(text)

        llm_schema = None
        try:
            llm_schema = self._extract_schema_by_llm(text)
        except Exception:
            llm_schema = None

        schema = self._merge_schema_candidates(rule_schema, llm_schema, text)
        schema = self.normalize_schema(schema)
        schema = self._repair_schema_with_rules(schema, text)

        if self._is_schema_poor_form(schema):
            fallback = self._fallback_schema_from_text(text)
            schema = self.normalize_schema(fallback)
        return normalize_backtranslation(text, schema)

    def compare_schemas(
        self,
        original: SemanticSchema,
        backtranslated: SemanticSchema,
    ) -> tuple[float, str]:
        score = 0.0
        reasons: list[str] = []

        quantifier_score = (
            1.0
            if self._normalize_quantifiers(original.quantifiers) == self._normalize_quantifiers(backtranslated.quantifiers)
            else 0.0
        )
        score += 0.25 * quantifier_score
        if quantifier_score == 1.0:
            reasons.append("quantifiers match")

        object_match = self.bipartite_match(original.objects, backtranslated.objects)
        score += 0.15 * object_match.normalized_score
        if object_match.normalized_score > 0.7:
            reasons.append("objects align")

        type_score = 1.0 if self._normalized_variable_types(original) == self._normalized_variable_types(backtranslated) else 0.0
        score += 0.1 * type_score
        if type_score == 1.0:
            reasons.append("variable types match")

        assumption_match = self.bipartite_match(original.assumptions, backtranslated.assumptions)
        score += 0.2 * assumption_match.normalized_score
        if assumption_match.normalized_score > 0.7:
            reasons.append("assumptions align")

        conclusion_score = self._semantic_string_similarity(original.conclusion, backtranslated.conclusion)
        score += 0.2 * conclusion_score
        if conclusion_score > 0.7:
            reasons.append("conclusion matches")

        logic_score = self._logic_shape_score(original, backtranslated)
        score += 0.1 * logic_score
        if logic_score == 1.0:
            reasons.append("logical structure matches")

        if not reasons:
            return 0.0, "limited semantic alignment"

        if assumption_match.unmatched_left:
            reasons.append("some original assumptions were not matched")
        if assumption_match.unmatched_right:
            reasons.append("candidate introduces extra assumptions")

        return score, "; ".join(reasons)

    def judge_equivalence(
        self,
        original_text: str,
        backtranslation: str,
    ) -> tuple[str, str]:
        messages = [
            {
                "role": "system",
                "content": (
                    "You compare two mathematical statements for semantic equivalence. "
                    "Return only valid JSON with no markdown fences and no explanation.\n\n"
                    'Use exactly this schema: {"label":"string","reason":"string"}\n\n'
                    "Allowed labels: Equivalent, Stronger, Weaker, Contradictory, TypeMismatch, Ambiguous."
                ),
            },
            {
                "role": "user",
                "content": (
                    f"Original statement: {original_text}\n\n"
                    f"Backtranslated statement: {backtranslation}"
                ),
            },
        ]

        rendered = self.tokenizer.apply_chat_template(
            messages,
            tokenize=False,
            add_generation_prompt=True,
        )

        model_inputs = self.tokenizer([rendered], return_tensors="pt").to(self.model.device)
        generated_ids = self.model.generate(
            **model_inputs,
            max_new_tokens=128,
            do_sample=False,
        )

        output_ids = generated_ids[0][len(model_inputs.input_ids[0]) :]
        raw_text = self.tokenizer.decode(output_ids, skip_special_tokens=True).strip()

        json_text = self._extract_json_object(raw_text)
        json_text = self._clean_json_text(json_text)
        return parse_judgment(json_text)

    def _extract_schema_by_llm(self, text: str) -> SemanticSchema:
        messages = [
            {
                "role": "system",
                "content": (
                    "Convert a mathematical English statement into a semantic schema. "
                    "Return only valid JSON with no markdown fences and no explanation.\n\n"
                    "Use exactly this schema:\n"
                    '{"objects":["string"],'
                    '"variable_types":["string"],'
                    '"quantifiers":["string"],'
                    '"assumptions":["string"],'
                    '"conclusion":"string",'
                    '"implication_direction":"string or null"}\n\n'
                    "Requirements:\n"
                    "1. objects, variable_types, quantifiers, and assumptions must always be JSON arrays.\n"
                    "2. If a field has no values, return an empty array.\n"
                    "3. Do not invent variables, assumptions, or quantifiers that are not present in the statement.\n"
                    "4. quantifiers may only contain values like forall, exists, exists_unique.\n"
                    "5. assumptions must contain only antecedent conditions, not the full theorem.\n"
                    "6. conclusion must contain only the consequent statement, not the full theorem.\n"
                    "7. implication_direction must be 'forward' only when the statement has an if-then or assumption-implies-conclusion structure; otherwise null.\n"
                    "8. Preserve nested quantifier order.\n"
                    "9. Preserve uniqueness, biconditionals, negation, conjunction, and disjunction.\n"
                    "10. Return only the JSON object."
                ),
            },
            {
                "role": "user",
                "content": f"Statement: {text}",
            },
        ]

        rendered = self.tokenizer.apply_chat_template(
            messages,
            tokenize=False,
            add_generation_prompt=True,
        )

        model_inputs = self.tokenizer([rendered], return_tensors="pt").to(self.model.device)
        generated_ids = self.model.generate(
            **model_inputs,
            max_new_tokens=256,
            do_sample=False,
        )

        output_ids = generated_ids[0][len(model_inputs.input_ids[0]) :]
        raw_text = self.tokenizer.decode(output_ids, skip_special_tokens=True).strip()

        json_text = self._extract_json_object(raw_text)
        json_text = self._clean_json_text(json_text)
        data = decode_model_json(json_text)
        normalized = self._coerce_schema_data(data)
        return SemanticSchema.model_validate(normalized)

    def _extract_schema_by_rules(self, text: str) -> SemanticSchema:
        lowered = text.strip().lower()
        objects = self._extract_text_objects(text)
        variable_types = self._extract_text_types(lowered, objects)
        quantifiers = self._extract_text_quantifiers(lowered)
        assumptions, conclusion, implication_direction = self._extract_text_logic(lowered, objects)

        return SemanticSchema(
            objects=objects,
            variable_types=variable_types,
            quantifiers=quantifiers,
            assumptions=assumptions,
            conclusion=conclusion,
            implication_direction=implication_direction,
            has_biconditional=(" if and only if " in lowered or " iff " in lowered),
            has_negation=(" not " in lowered or "¬" in text),
            has_disjunction=(" or " in lowered or "∨" in text),
            has_conjunction=(" and " in lowered or "∧" in text),
            nested_quantifiers=quantifiers[1:],
        )

    def _merge_schema_candidates(
        self,
        rule_schema: SemanticSchema,
        llm_schema: SemanticSchema | None,
        text: str,
    ) -> SemanticSchema:
        if llm_schema is None:
            return rule_schema

        conclusion = rule_schema.conclusion
        if not conclusion or conclusion == text.strip().lower():
            conclusion = llm_schema.conclusion

        assumptions = rule_schema.assumptions or llm_schema.assumptions

        return SemanticSchema(
            objects=rule_schema.objects or llm_schema.objects,
            variable_types=rule_schema.variable_types or llm_schema.variable_types,
            quantifiers=rule_schema.quantifiers or llm_schema.quantifiers,
            assumptions=assumptions,
            conclusion=conclusion,
            implication_direction=rule_schema.implication_direction or llm_schema.implication_direction,
            has_biconditional=rule_schema.has_biconditional or llm_schema.has_biconditional,
            has_negation=rule_schema.has_negation or llm_schema.has_negation,
            has_disjunction=rule_schema.has_disjunction or llm_schema.has_disjunction,
            has_conjunction=rule_schema.has_conjunction or llm_schema.has_conjunction,
            nested_quantifiers=rule_schema.nested_quantifiers or llm_schema.nested_quantifiers,
        )

    def normalize_schema(self, schema: SemanticSchema) -> SemanticSchema:
        return SemanticSchema(
            objects=[obj.strip() for obj in schema.objects if obj.strip()],
            variable_types=[self._normalize_type_name(value) for value in schema.variable_types],
            quantifiers=self._normalize_quantifiers(schema.quantifiers),
            assumptions=[self._normalize_math_text(value) for value in schema.assumptions],
            conclusion=self._normalize_math_text(schema.conclusion),
            implication_direction=self._normalize_implication_direction(schema.implication_direction),
            has_biconditional=schema.has_biconditional or ("↔" in schema.conclusion),
            has_negation=schema.has_negation or ("¬" in schema.conclusion) or any("¬" in value for value in schema.assumptions),
            has_disjunction=schema.has_disjunction or ("∨" in schema.conclusion),
            has_conjunction=schema.has_conjunction or ("∧" in schema.conclusion),
            nested_quantifiers=self._normalize_quantifiers(schema.nested_quantifiers),
        )

    def bipartite_match(
        self,
        left_items: list[str],
        right_items: list[str],
    ) -> MatchingResult:
        if not left_items and not right_items:
            return MatchingResult([], [], [], 1.0)
        if not left_items:
            return MatchingResult([], [], right_items, 0.0)
        if not right_items:
            return MatchingResult([], left_items, [], 0.0)

        best_score = -1.0
        best_pairs: list[MatchPair] = []

        if len(left_items) <= len(right_items):
            for perm in permutations(right_items, len(left_items)):
                total = 0.0
                pairs: list[MatchPair] = []
                for left, right in zip(left_items, perm):
                    pair_score = self._semantic_string_similarity(left, right)
                    total += pair_score
                    pairs.append(MatchPair(left=left, right=right, score=pair_score))
                if total > best_score:
                    best_score = total
                    best_pairs = pairs
        else:
            for perm in permutations(left_items, len(right_items)):
                total = 0.0
                pairs = []
                for left, right in zip(perm, right_items):
                    pair_score = self._semantic_string_similarity(left, right)
                    total += pair_score
                    pairs.append(MatchPair(left=left, right=right, score=pair_score))
                if total > best_score:
                    best_score = total
                    best_pairs = pairs

        matched_left = {pair.left for pair in best_pairs}
        matched_right = {pair.right for pair in best_pairs}

        unmatched_left = [item for item in left_items if item not in matched_left]
        unmatched_right = [item for item in right_items if item not in matched_right]
        denom = max(len(left_items), len(right_items), 1)

        return MatchingResult(
            pairs=best_pairs,
            unmatched_left=unmatched_left,
            unmatched_right=unmatched_right,
            normalized_score=max(best_score, 0.0) / denom,
        )

    def _logic_shape_score(self, original: SemanticSchema, candidate: SemanticSchema) -> float:
        score = 1.0

        if original.has_biconditional != candidate.has_biconditional:
            score -= 0.4
        if original.has_negation != candidate.has_negation:
            score -= 0.3
        if original.has_disjunction != candidate.has_disjunction:
            score -= 0.2
        if original.has_conjunction != candidate.has_conjunction:
            score -= 0.2
        if self._normalize_quantifiers(original.nested_quantifiers) != self._normalize_quantifiers(candidate.nested_quantifiers):
            score -= 0.3
        if self._normalized_implication_direction(original) != self._normalized_implication_direction(candidate):
            score -= 0.3

        return max(0.0, score)

    def _extract_text_quantifiers(self, lowered: str) -> list[str]:
        quantifiers: list[str] = []

        if any(prefix in lowered for prefix in ["for every", "for all", "for any", "every "]):
            quantifiers.append("forall")

        unique_count = len(re.findall(r"there exists a unique|there is a unique|exactly one", lowered))
        exists_count = len(re.findall(r"there exists|there is|exists ", lowered))

        if unique_count > 0:
            quantifiers.extend(["exists_unique"] * unique_count)
        elif exists_count > 0:
            quantifiers.extend(["exists"] * exists_count)

        return quantifiers

    def _extract_text_objects(self, text: str) -> list[str]:
        lowered = text.lower()
        objects: list[str] = []

        typed_matches = re.findall(
            r"(?:natural number|integer|real number|rational number)\s+([a-z])\b",
            lowered,
        )
        for match in typed_matches:
            if match not in objects:
                objects.append(match)

        bare_matches = re.findall(r"\b([a-z])\b", lowered)
        for match in bare_matches:
            if match in {"a", "i"}:
                continue
            if match not in objects and re.search(rf"\b{match}\s*=", lowered):
                objects.append(match)

        return objects

    def _extract_text_types(self, lowered: str, objects: list[str]) -> list[str]:
        variable_types: list[str] = []

        for obj in objects:
            if re.search(rf"natural number\s+{obj}\b", lowered):
                variable_types.append("Nat")
            elif re.search(rf"integer\s+{obj}\b", lowered):
                variable_types.append("Int")
            elif re.search(rf"real number\s+{obj}\b", lowered):
                variable_types.append("Real")
            elif re.search(rf"rational number\s+{obj}\b", lowered):
                variable_types.append("Rat")
            else:
                variable_types.append(self._infer_default_type_from_text(lowered))

        return variable_types

    def _infer_default_type_from_text(self, lowered: str) -> str:
        if "natural number" in lowered or "natural numbers" in lowered:
            return "Nat"
        if "integer" in lowered or "integers" in lowered:
            return "Int"
        if "real number" in lowered or "real numbers" in lowered:
            return "Real"
        if "rational number" in lowered or "rational numbers" in lowered:
            return "Rat"
        return "Prop"

    def _extract_text_logic(
        self,
        lowered: str,
        objects: list[str],
    ) -> tuple[list[str], str, str | None]:
        iff_parts = self._extract_iff_parts(lowered)
        if iff_parts is not None:
            left, right = iff_parts
            return [], f"{self._canonicalize_clause(left, objects)} ↔ {self._canonicalize_clause(right, objects)}", None

        conditional_parts = self._extract_if_then_parts(lowered)
        if conditional_parts is not None:
            antecedent, consequent = conditional_parts
            assumptions = [
                self._canonicalize_clause(part, objects)
                for part in self._split_text_conjunctions(antecedent)
            ]
            assumptions = [part for part in assumptions if part.strip()]
            return assumptions, self._canonicalize_clause(consequent, objects), "forward"

        conclusion = lowered.strip(" .")
        if objects and len(self._normalize_quantifiers(self._extract_text_quantifiers(lowered))) >= 2:
            nested = self._extract_nested_quantified_text(lowered)
            if nested is not None:
                return [], nested, None

        return [], self._canonicalize_clause(conclusion, objects), None

    def _split_text_conjunctions(self, text: str) -> list[str]:
        return [part.strip() for part in re.split(r"\band\b", text) if part.strip()]

    def _split_text_disjunctions(self, text: str) -> list[str]:
        return [part.strip() for part in re.split(r"\bor\b", text) if part.strip()]

    def _extract_if_then_parts(self, lowered: str) -> tuple[str, str] | None:
        match = re.search(r"\bif\s+(.+?)\s+then\s+(.+)", lowered)
        if not match:
            return None
        return match.group(1).strip(" ."), match.group(2).strip(" .")

    def _extract_iff_parts(self, lowered: str) -> tuple[str, str] | None:
        if " if and only if " in lowered:
            left, right = lowered.split(" if and only if ", 1)
            return left.strip(" ."), right.strip(" .")
        if " iff " in lowered:
            left, right = lowered.split(" iff ", 1)
            return left.strip(" ."), right.strip(" .")
        return None

    def _extract_nested_quantified_text(self, lowered: str) -> str | None:
        unique_match = re.search(
            r"for (?:every|all|any).+?,\s*there exists a unique .+? ([a-z]) such that (.+)",
            lowered,
        )
        if unique_match:
            witness = unique_match.group(1)
            body = unique_match.group(2).strip(" .")
            witness_type = self._infer_default_type_from_text(lowered)
            return f"exists_unique {witness} : {witness_type}, {body}"

        exists_match = re.search(
            r"for (?:every|all|any).+?,\s*there exists .+? ([a-z]) such that (.+)",
            lowered,
        )
        if exists_match:
            witness = exists_match.group(1)
            body = exists_match.group(2).strip(" .")
            witness_type = self._infer_default_type_from_text(lowered)
            return f"exists {witness} : {witness_type}, {body}"

        return None

    def _canonicalize_clause(self, text: str, objects: list[str]) -> str:
        normalized = text.strip(" .")

        if " if and only if " in normalized or " iff " in normalized:
            parts = self._extract_iff_parts(normalized)
            if parts is not None:
                return f"{self._canonicalize_clause(parts[0], objects)} ↔ {self._canonicalize_clause(parts[1], objects)}"

        if " or " in normalized:
            pieces = [self._canonicalize_clause(part, objects) for part in self._split_text_disjunctions(normalized)]
            return " ∨ ".join(piece for piece in pieces if piece)

        if " and " in normalized:
            pieces = [self._canonicalize_clause(part, objects) for part in self._split_text_conjunctions(normalized)]
            nonempty = [piece for piece in pieces if piece]
            if len(nonempty) > 1:
                return " ∧ ".join(nonempty)
            if nonempty:
                return nonempty[0]

        for obj in objects:
            normalized = normalized.replace(f"{obj} is even", f"Even {obj}")
            normalized = normalized.replace(f"{obj} is odd", f"Odd {obj}")
            normalized = normalized.replace(f"{obj} is prime", f"Prime {obj}")
            normalized = normalized.replace(f"{obj} is not even", f"¬ Even {obj}")
            normalized = normalized.replace(f"{obj} is not odd", f"¬ Odd {obj}")
            normalized = normalized.replace(f"{obj} is not prime", f"¬ Prime {obj}")
            normalized = normalized.replace(f"{obj} squared is even", f"Even ({obj} ^ 2)")
            normalized = normalized.replace(f"{obj}^2 is even", f"Even ({obj} ^ 2)")
            normalized = normalized.replace(f"{obj} ^ 2 is even", f"Even ({obj} ^ 2)")
            normalized = re.sub(rf"\b{obj}\s+is\s+greater than\s+(\d+)", rf"{obj} > \1", normalized)
            normalized = re.sub(rf"\b{obj}\s+greater than\s+(\d+)", rf"{obj} > \1", normalized)
            normalized = re.sub(rf"\b{obj}\s+is\s+less than\s+(\d+)", rf"{obj} < \1", normalized)
            normalized = re.sub(rf"\b{obj}\s+less than\s+(\d+)", rf"{obj} < \1", normalized)
            normalized = re.sub(rf"\b{obj}\s+is\s+equal to\s+(\d+)", rf"{obj} = \1", normalized)
            normalized = re.sub(rf"\b{obj}\s+equal to\s+(\d+)", rf"{obj} = \1", normalized)

        normalized = normalized.replace("there exists exactly one", "exists_unique")
        normalized = normalized.replace("there exists a unique", "exists_unique")
        normalized = normalized.replace("exactly one", "exists_unique")
        normalized = normalized.replace("there exists", "exists")
        normalized = normalized.replace("for every", "forall")
        normalized = normalized.replace("for all", "forall")
        normalized = normalized.replace("for any", "forall")
        normalized = normalized.replace("equals", "=")
        normalized = re.sub(r"\s+", " ", normalized)
        return normalized.strip(" .")

    def _repair_schema_with_rules(self, schema: SemanticSchema, text: str) -> SemanticSchema:
        lowered = text.strip().lower()
        quantifiers = self._normalize_quantifiers(schema.quantifiers or self._extract_text_quantifiers(lowered))
        objects = schema.objects or self._extract_text_objects(text)
        variable_types = schema.variable_types or self._extract_text_types(lowered, objects)
        assumptions = schema.assumptions
        conclusion = schema.conclusion
        implication_direction = schema.implication_direction

        if not assumptions and implication_direction == "forward":
            rule_assumptions, rule_conclusion, _ = self._extract_text_logic(lowered, objects)
            if rule_assumptions:
                assumptions = rule_assumptions
                conclusion = rule_conclusion

        return self.normalize_schema(
            SemanticSchema(
                objects=objects,
                variable_types=variable_types,
                quantifiers=quantifiers,
                assumptions=assumptions,
                conclusion=conclusion,
                implication_direction=implication_direction,
                has_biconditional=schema.has_biconditional,
                has_negation=schema.has_negation,
                has_disjunction=schema.has_disjunction,
                has_conjunction=schema.has_conjunction,
                nested_quantifiers=quantifiers[1:],
            )
        )

    def _extract_json_object(self, text: str) -> str:
        start = text.find("{")
        end = text.rfind("}")
        if start == -1 or end == -1 or end <= start:
            raise ValueError(f"Model did not return a valid JSON object: {text}")
        return text[start : end + 1]

    def _clean_json_text(self, text: str) -> str:
        return text.replace("\\(", "(").replace("\\)", ")")

    def _coerce_schema_data(self, data: dict) -> dict:
        objects = data.get("objects", [])
        if isinstance(objects, str):
            objects = [objects] if objects.strip() else []

        variable_types = data.get("variable_types", [])
        if isinstance(variable_types, str):
            variable_types = [variable_types] if variable_types.strip() else []

        quantifiers = data.get("quantifiers", [])
        if isinstance(quantifiers, str):
            quantifiers = [quantifiers] if quantifiers.strip() else []

        assumptions = data.get("assumptions", [])
        if isinstance(assumptions, str):
            assumptions = [assumptions] if assumptions.strip() else []

        conclusion = data.get("conclusion", "")
        if not isinstance(conclusion, str):
            conclusion = str(conclusion)

        implication_direction = self._normalize_implication_direction(data.get("implication_direction"))

        return {
            "objects": self._clean_string_list(objects),
            "variable_types": self._clean_string_list(variable_types),
            "quantifiers": self._normalize_quantifiers(self._clean_string_list(quantifiers)),
            "assumptions": self._clean_string_list(assumptions),
            "conclusion": conclusion.strip(),
            "implication_direction": implication_direction,
            "has_biconditional": bool(data.get("has_biconditional", False)),
            "has_negation": bool(data.get("has_negation", False)),
            "has_disjunction": bool(data.get("has_disjunction", False)),
            "has_conjunction": bool(data.get("has_conjunction", False)),
            "nested_quantifiers": self._normalize_quantifiers(self._clean_string_list(data.get("nested_quantifiers", []))),
        }

    def _normalize_quantifiers(self, quantifiers: list[str]) -> list[str]:
        normalized: list[str] = []
        for value in quantifiers:
            q = value.strip().lower()
            if q in {"forall", "for all", "forany", "for_any", "for every", "for any"}:
                normalized.append("forall")
            elif q in {"exists", "there exists"}:
                normalized.append("exists")
            elif q in {"exists_unique", "exists unique", "unique existence", "exactly one"}:
                normalized.append("exists_unique")
        return normalized

    def _normalize_implication_direction(self, value: str | None) -> str | None:
        if value is None:
            return None
        lowered = value.strip().lower()
        if lowered in {"forward", "implies", "if-then"}:
            return "forward"
        return None

    def _clean_string_list(self, values: list[str]) -> list[str]:
        cleaned: list[str] = []
        for value in values:
            stripped = str(value).strip()
            if stripped:
                cleaned.append(stripped)
        return cleaned

    def _is_schema_poor_form(self, schema: SemanticSchema) -> bool:
        if any(q not in {"forall", "exists", "exists_unique"} for q in schema.quantifiers):
            return True
        if schema.implication_direction not in {None, "forward"}:
            return True
        if not isinstance(schema.conclusion, str) or not schema.conclusion.strip():
            return True
        if schema.assumptions and len(schema.assumptions) == 1:
            assumption = schema.assumptions[0].lower()
            if any(marker in assumption for marker in ["forall", "->", "→"]):
                return True
        if "exactly one" in schema.conclusion.lower() and "exists_unique" not in schema.quantifiers:
            return True
        return False

    def _fallback_schema_from_text(self, text: str) -> SemanticSchema:
        lowered = text.strip().lower()
        objects = self._extract_text_objects(text)
        quantifiers = self._extract_text_quantifiers(lowered)
        variable_types = self._extract_text_types(lowered, objects)
        assumptions, conclusion, implication_direction = self._extract_text_logic(lowered, objects)
        return SemanticSchema(
            objects=objects,
            variable_types=variable_types,
            quantifiers=quantifiers,
            assumptions=assumptions,
            conclusion=conclusion or text.strip(),
            implication_direction=implication_direction,
            has_biconditional=(" if and only if " in lowered or " iff " in lowered),
            has_negation=(" not " in lowered or "¬" in text),
            has_disjunction=(" or " in lowered or "∨" in text),
            has_conjunction=(" and " in lowered or "∧" in text),
            nested_quantifiers=quantifiers[1:],
        )

    def _normalized_variable_types(self, schema: SemanticSchema) -> list[str]:
        return [self._normalize_type_name(value) for value in schema.variable_types]

    def _normalized_implication_direction(self, schema: SemanticSchema) -> str | None:
        if schema.implication_direction is not None:
            return schema.implication_direction
        text = " ".join(schema.assumptions + [schema.conclusion]).strip().lower()
        if schema.assumptions or ("if " in text and " then " in text):
            return "forward"
        return None

    def _normalize_type_name(self, value: str) -> str:
        lowered = value.strip().lower()
        type_map = {
            "nat": "nat",
            "natural": "nat",
            "natural number": "nat",
            "natural numbers": "nat",
            "int": "int",
            "integer": "int",
            "integers": "int",
            "real": "real",
            "real number": "real",
            "real numbers": "real",
            "rat": "rat",
            "rational": "rat",
            "rationals": "rat",
            "prop": "prop",
        }
        return type_map.get(lowered, lowered)

    def _normalize_math_text(self, text: str) -> str:
        normalized = text.strip().lower()
        normalized = normalized.replace("\\(", "").replace("\\)", "")
        replacements = {
            "is also even": "is even",
            "for any natural number": "forall nat",
            "for all natural numbers": "forall nat",
            "for every natural number": "forall nat",
            "for all": "forall",
            "for every": "forall",
            "there exists a unique": "exists_unique",
            "there is a unique": "exists_unique",
            "exactly one": "exists_unique",
            "there exists": "exists",
            "there is": "exists",
            "if and only if": "↔",
            " iff ": " ↔ ",
            " or ": " ∨ ",
            " and ": " ∧ ",
            "equals": "=",
        }
        for old, new in replacements.items():
            normalized = normalized.replace(old, new)

        normalized = re.sub(r"\bn is even\b", "even n", normalized)
        normalized = re.sub(r"\bn is odd\b", "odd n", normalized)
        normalized = re.sub(r"\bn is prime\b", "prime n", normalized)
        normalized = normalized.replace("n^2 is even", "even (n ^ 2)")
        normalized = normalized.replace("n² is even", "even (n ^ 2)")
        normalized = normalized.replace("n ^ 2 is even", "even (n ^ 2)")
        normalized = re.sub(r"\s+", " ", normalized)
        return normalized.strip(" .")

    def _semantic_string_similarity(self, left: str, right: str) -> float:
        a = self._normalize_math_text(left)
        b = self._normalize_math_text(right)

        if a == b:
            return 1.0

        a_tokens = set(a.split())
        b_tokens = set(b.split())
        if not a_tokens or not b_tokens:
            return 0.0

        score = len(a_tokens & b_tokens) / len(a_tokens | b_tokens)

        if ("even" in a) != ("even" in b):
            score -= 0.3
        if ("odd" in a) != ("odd" in b):
            score -= 0.3
        if ("prime" in a) != ("prime" in b):
            score -= 0.3
        if ("¬" in a or "not" in a) != ("¬" in b or "not" in b):
            score -= 0.4
        if ("∨" in a) != ("∨" in b):
            score -= 0.2
        if ("∧" in a) != ("∧" in b):
            score -= 0.2
        if ("↔" in a) != ("↔" in b):
            score -= 0.3

        return max(0.0, min(1.0, score))
