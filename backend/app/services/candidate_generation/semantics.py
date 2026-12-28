import json
import re

from app.models.schemas import StructuredTheorem


class CandidateSemanticsMixin:
    def _structured_semantic_key(self, structured: StructuredTheorem) -> str:
        variables = [
            (variable.name.strip(), self._canonicalize_type_name(variable.type))
            for variable in structured.variables
        ]
        quantifiers = [self._canonicalize_quantifier_name(q) for q in structured.quantifiers]
        hypotheses = sorted(self._canonicalize_structured_statement(hyp.statement) for hyp in structured.hypotheses)
        conclusion = self._canonicalize_structured_statement(structured.conclusion)
        payload = {
            "domain": structured.domain.strip().lower(),
            "variables": variables,
            "quantifiers": quantifiers,
            "hypotheses": hypotheses,
            "conclusion": conclusion,
        }
        return json.dumps(payload, sort_keys=True)

    def _normalize_structured_theorem(self, structured: StructuredTheorem) -> StructuredTheorem:
        quantifiers = [self._canonicalize_quantifier_name(quantifier) for quantifier in structured.quantifiers]
        hypotheses = [
            {
                "name": self._normalize_hypothesis_name(hypothesis.name, hypothesis.statement),
                "statement": self._normalize_symbolic_statement(hypothesis.statement),
            }
            for hypothesis in structured.hypotheses
        ]
        conclusion = self._normalize_symbolic_statement(structured.conclusion)

        if quantifiers and quantifiers[0] == "exists":
            stripped_conclusion = self._strip_leading_existential_binder(conclusion)
            if stripped_conclusion != conclusion:
                conclusion = stripped_conclusion
            if hypotheses:
                body_parts = [hypothesis["statement"] for hypothesis in hypotheses]
                if conclusion and conclusion not in body_parts:
                    body_parts.append(conclusion)
                conclusion = " ∧ ".join(body_parts)
                hypotheses = []

        return StructuredTheorem.model_validate(
            {
                "domain": structured.domain,
                "variables": [
                    {"name": variable.name.strip(), "type": self._canonicalize_type_name(variable.type)}
                    for variable in structured.variables
                ],
                "quantifiers": quantifiers,
                "hypotheses": hypotheses,
                "conclusion": conclusion,
            }
        )

    def _coerce_structured_payload(self, data: dict) -> dict:
        domain = data.get("domain", "")
        default_type = self._infer_default_type_from_domain(domain)

        raw_variables = data.get("variables", [])
        variables: list[dict[str, str]] = []
        if isinstance(raw_variables, list):
            for variable in raw_variables:
                if isinstance(variable, dict):
                    name = str(variable.get("name", "")).strip()
                    var_type = str(variable.get("type", default_type)).strip() or default_type
                    if name:
                        variables.append({"name": name, "type": var_type})
                elif isinstance(variable, str):
                    name = variable.strip()
                    if name:
                        variables.append({"name": name, "type": default_type})

        raw_hypotheses = data.get("hypotheses", [])
        hypotheses: list[dict[str, str]] = []
        if isinstance(raw_hypotheses, list):
            for index, hypothesis in enumerate(raw_hypotheses, start=1):
                if isinstance(hypothesis, dict):
                    name = str(hypothesis.get("name", f"h{index}")).strip() or f"h{index}"
                    statement = str(hypothesis.get("statement", "")).strip()
                    if statement:
                        hypotheses.append({"name": name, "statement": statement})
                elif isinstance(hypothesis, str):
                    statement = hypothesis.strip()
                    if statement:
                        hypotheses.append({"name": f"h{index}", "statement": statement})

        raw_quantifiers = data.get("quantifiers", [])
        if isinstance(raw_quantifiers, str):
            quantifiers = [raw_quantifiers]
        elif isinstance(raw_quantifiers, list):
            quantifiers = [str(value).strip() for value in raw_quantifiers if str(value).strip()]
        else:
            quantifiers = []

        conclusion = data.get("conclusion", "")
        if not isinstance(conclusion, str):
            conclusion = str(conclusion)

        return {
            "domain": str(domain),
            "variables": variables,
            "quantifiers": quantifiers,
            "hypotheses": hypotheses,
            "conclusion": conclusion.strip(),
        }

    def _infer_default_type_from_domain(self, domain: str) -> str:
        lowered = domain.strip().lower()
        if "natural" in lowered:
            return "Nat"
        if "integer" in lowered:
            return "Int"
        if "real" in lowered:
            return "Real"
        if "rational" in lowered:
            return "Rat"
        return "Nat"

    def _apply_text_guided_repairs(self, theorem_text: str, structured: StructuredTheorem) -> StructuredTheorem:
        lowered = theorem_text.strip().lower()
        ground_fact = self._extract_ground_fact_conclusion(lowered)
        if ground_fact is not None:
            return StructuredTheorem.model_validate(
                {
                    "domain": structured.domain or "Nat",
                    "variables": [],
                    "quantifiers": [],
                    "hypotheses": [],
                    "conclusion": ground_fact,
                }
            )

        if not structured.variables:
            return structured

        primary_quantifier = structured.quantifiers[0] if structured.quantifiers else "forall"
        variable_names = [variable.name for variable in structured.variables]
        first_variable = variable_names[0]
        witness_type = self._infer_default_type_from_domain(structured.domain)

        if primary_quantifier == "forall":
            nested_existential = self._extract_nested_existential_conclusion(lowered, variable_names, witness_type)
            if nested_existential is not None:
                return StructuredTheorem.model_validate(
                    {
                        "domain": structured.domain,
                        "variables": [variable.model_dump() for variable in structured.variables],
                        "quantifiers": list(structured.quantifiers),
                        "hypotheses": [],
                        "conclusion": nested_existential,
                    }
                )

        if primary_quantifier != "forall" and self._text_implies_unique_existence(lowered):
            existential_body = self._extract_existential_body(lowered, first_variable)
            if existential_body is not None:
                return StructuredTheorem.model_validate(
                    {
                        "domain": structured.domain,
                        "variables": [variable.model_dump() for variable in structured.variables],
                        "quantifiers": ["exists_unique"],
                        "hypotheses": [],
                        "conclusion": existential_body,
                    }
                )

        if primary_quantifier in {"exists", "exists_unique"}:
            existential_body = self._extract_existential_body(lowered, first_variable)
            if existential_body is not None:
                return StructuredTheorem.model_validate(
                    {
                        "domain": structured.domain,
                        "variables": [variable.model_dump() for variable in structured.variables],
                        "quantifiers": list(structured.quantifiers),
                        "hypotheses": [],
                        "conclusion": existential_body,
                    }
                )

        if primary_quantifier != "forall":
            return structured

        repaired_hypotheses = [hypothesis.model_dump() for hypothesis in structured.hypotheses]
        repaired_conclusion = structured.conclusion
        repairs: list[dict[str, str]] = []
        modifier_map = {"even": "Even", "odd": "Odd", "prime": "Prime"}

        for modifier, predicate in modifier_map.items():
            if self._text_implies_universal_modifier(lowered, modifier):
                target_statement = f"{predicate} {first_variable}"
                if not any(hyp.statement == target_statement for hyp in structured.hypotheses):
                    repairs.append({"name": modifier, "statement": target_statement})

        for statement in self._extract_universal_comparative_hypotheses(lowered, first_variable):
            if not any(hyp.statement == statement for hyp in structured.hypotheses):
                repairs.append({"name": "comparison", "statement": statement})

        iff_parts = self._extract_iff_parts(lowered)
        if iff_parts is not None:
            left_symbolic = self._symbolize_clause_text(iff_parts[0], variable_names)
            right_symbolic = self._symbolize_clause_text(iff_parts[1], variable_names)
            if left_symbolic is not None and right_symbolic is not None:
                repaired_hypotheses = []
                repaired_conclusion = f"{left_symbolic} ↔ {right_symbolic}"

        conditional_parts = self._extract_if_then_parts(lowered)
        if conditional_parts is not None:
            antecedent_text, consequent_text = conditional_parts
            antecedent_statements = self._symbolize_conjunctive_text(antecedent_text, variable_names)
            if antecedent_statements:
                repaired_hypotheses = [
                    {"name": f"condition_{index + 1}", "statement": statement}
                    for index, statement in enumerate(antecedent_statements)
                ]
            for statement in antecedent_statements:
                if not any(hyp["statement"] == statement for hyp in repaired_hypotheses) and not any(
                    repair["statement"] == statement for repair in repairs
                ):
                    repairs.append({"name": "condition", "statement": statement})

            symbolic_consequent = self._symbolize_clause_text(consequent_text, variable_names)
            if symbolic_consequent is not None:
                repaired_conclusion = symbolic_consequent

        if not repairs and repaired_conclusion == structured.conclusion and len(repaired_hypotheses) == len(structured.hypotheses):
            return structured

        return StructuredTheorem.model_validate(
            {
                "domain": structured.domain,
                "variables": [variable.model_dump() for variable in structured.variables],
                "quantifiers": list(structured.quantifiers),
                "hypotheses": repaired_hypotheses + repairs,
                "conclusion": repaired_conclusion,
            }
        )

    def _text_implies_universal_modifier(self, lowered_text: str, modifier: str) -> bool:
        return any(f"{prefix} {modifier} " in lowered_text for prefix in ["every", "any", "all", "for every", "for any"])

    def _text_implies_unique_existence(self, lowered_text: str) -> bool:
        phrases = ["there exists a unique ", "there is a unique ", "exists a unique ", "exists unique ", "exactly one "]
        return any(phrase in lowered_text for phrase in phrases)

    def _passes_text_consistency_checks(self, theorem_text: str, structured: StructuredTheorem) -> bool:
        lowered = theorem_text.strip().lower()
        ground_fact = self._extract_ground_fact_conclusion(lowered)
        if ground_fact is not None:
            return not structured.variables and not structured.quantifiers and not structured.hypotheses and structured.conclusion == ground_fact

        if not structured.variables:
            return True

        primary_quantifier = structured.quantifiers[0] if structured.quantifiers else "forall"
        if primary_quantifier == "forall":
            nested_existential = self._extract_nested_existential_conclusion(
                lowered,
                [variable.name for variable in structured.variables],
                self._infer_default_type_from_domain(structured.domain),
            )
            if nested_existential is not None:
                return not structured.hypotheses and structured.conclusion == nested_existential

        if self._text_implies_unique_existence(lowered):
            if primary_quantifier != "exists_unique":
                return False
            existential_body = self._extract_existential_body(lowered, structured.variables[0].name)
            if existential_body is not None and structured.conclusion != existential_body:
                return False
            return not structured.hypotheses

        if primary_quantifier in {"exists", "exists_unique"}:
            existential_body = self._extract_existential_body(lowered, structured.variables[0].name)
            if existential_body is not None:
                return not structured.hypotheses and structured.conclusion == existential_body

        if primary_quantifier != "forall":
            return True

        variable_names = [variable.name for variable in structured.variables]
        first_variable = variable_names[0]
        required_predicates: list[str] = []
        if self._text_implies_universal_modifier(lowered, "even"):
            required_predicates.append(f"Even {first_variable}")
        if self._text_implies_universal_modifier(lowered, "odd"):
            required_predicates.append(f"Odd {first_variable}")
        if self._text_implies_universal_modifier(lowered, "prime"):
            required_predicates.append(f"Prime {first_variable}")

        for required in required_predicates:
            if not any(hyp.statement == required for hyp in structured.hypotheses):
                return False

        for required in self._extract_universal_comparative_hypotheses(lowered, first_variable):
            if not any(hyp.statement == required for hyp in structured.hypotheses):
                return False

        iff_parts = self._extract_iff_parts(lowered)
        if iff_parts is not None:
            left_symbolic = self._symbolize_clause_text(iff_parts[0], variable_names)
            right_symbolic = self._symbolize_clause_text(iff_parts[1], variable_names)
            if left_symbolic is not None and right_symbolic is not None:
                return not structured.hypotheses and structured.conclusion == f"{left_symbolic} ↔ {right_symbolic}"

        conditional_parts = self._extract_if_then_parts(lowered)
        if conditional_parts is not None:
            antecedent_text, consequent_text = conditional_parts
            for required in self._symbolize_conjunctive_text(antecedent_text, variable_names):
                if not any(hyp.statement == required for hyp in structured.hypotheses):
                    return False
            symbolic_consequent = self._symbolize_clause_text(consequent_text, variable_names)
            if symbolic_consequent is not None and structured.conclusion != symbolic_consequent:
                return False

        return True

    def _extract_ground_fact_conclusion(self, lowered_text: str) -> str | None:
        for predicate_name, predicate_symbol in [("even", "Even"), ("odd", "Odd"), ("prime", "Prime")]:
            match = re.fullmatch(rf"\s*(\d+)\s+is\s+{predicate_name}\.?\s*", lowered_text)
            if match:
                return f"{predicate_symbol} {match.group(1)}"
        return None

    def _extract_universal_comparative_hypotheses(self, lowered_text: str, variable_name: str) -> list[str]:
        comparisons: list[str] = []
        for pattern, operator in [
            (r"greater than (\d+)", ">"),
            (r"less than (\d+)", "<"),
            (r"equal to (\d+)", "="),
            (r"at least (\d+)", ">="),
            (r"at most (\d+)", "<="),
        ]:
            for match in re.findall(pattern, lowered_text):
                comparisons.append(f"{variable_name} {operator} {match}")
        return list(dict.fromkeys(comparisons))

    def _extract_existential_body(self, lowered_text: str, variable_name: str) -> str | None:
        body_text = lowered_text.strip(" .")
        direct_equal_match = re.search(r"\bequal to (\d+)\b", body_text)
        if direct_equal_match and "such that" not in body_text:
            return f"{variable_name} = {direct_equal_match.group(1)}"

        prefix_patterns = [
            r"^there exists a unique [a-z\s]+? such that ",
            r"^there exists a [a-z\s]+? such that ",
            r"^there is a unique [a-z\s]+? such that ",
            r"^there is a [a-z\s]+? such that ",
            r"^exists a unique [a-z\s]+? such that ",
            r"^exists a [a-z\s]+? such that ",
            r"^there exists a unique [a-z\s]+? that ",
            r"^there exists a [a-z\s]+? that ",
            r"^there is a unique [a-z\s]+? that ",
            r"^there is a [a-z\s]+? that ",
            r"^exists a unique [a-z\s]+? that ",
            r"^exists a [a-z\s]+? that ",
            r"^there exists a unique [a-z\s]+? ",
            r"^there exists a [a-z\s]+? ",
            r"^there is a unique [a-z\s]+? ",
            r"^there is a [a-z\s]+? ",
            r"^exactly one [a-z\s]+? satisfies that ",
            r"^exactly one [a-z\s]+? satisfies ",
        ]

        for pattern in prefix_patterns:
            updated = re.sub(pattern, "", body_text)
            if updated != body_text:
                body_text = updated.strip(" .")
                break

        body_text = body_text.replace(" whose ", " and ")
        body_text = body_text.replace(" which is ", " is ")

        symbolic_parts = self._symbolize_conjunctive_text(body_text, [variable_name])
        if symbolic_parts:
            return " ∧ ".join(symbolic_parts)

        equal_match = re.search(r"equal to (\d+)", body_text)
        if equal_match:
            return f"{variable_name} = {equal_match.group(1)}"

        return self._symbolize_clause_text(body_text, [variable_name])

    def _extract_nested_existential_conclusion(self, lowered_text: str, outer_variable_names: list[str], witness_type: str) -> str | None:
        patterns = [
            ("∃!", r"there exists a unique [a-z\s]+?\s+([a-z])\s+such that\s+(.+)"),
            ("∃!", r"there is a unique [a-z\s]+?\s+([a-z])\s+such that\s+(.+)"),
            ("∃", r"there exists a [a-z\s]+?\s+([a-z])\s+such that\s+(.+)"),
            ("∃", r"there is a [a-z\s]+?\s+([a-z])\s+such that\s+(.+)"),
        ]

        for quantifier, pattern in patterns:
            match = re.search(pattern, lowered_text)
            if not match:
                continue

            witness_name = match.group(1)
            body_text = match.group(2).strip(" .")
            symbolic_body = self._symbolize_clause_text(body_text, [*outer_variable_names, witness_name])
            if symbolic_body is None:
                conjuncts = self._symbolize_conjunctive_text(body_text, [*outer_variable_names, witness_name])
                if conjuncts:
                    symbolic_body = " ∧ ".join(conjuncts)
            if symbolic_body is None:
                equal_match = re.search(r"equal to (\d+)", body_text)
                if equal_match:
                    symbolic_body = f"{witness_name} = {equal_match.group(1)}"
            if symbolic_body is not None:
                return f"{quantifier} {witness_name} : {witness_type}, {symbolic_body}"

        return None

    def _extract_if_then_parts(self, lowered_text: str) -> tuple[str, str] | None:
        match = re.search(r"\bif\s+(.+?)\s+then\s+(.+)", lowered_text)
        if not match:
            return None
        return match.group(1).strip(" ."), match.group(2).strip(" .")

    def _extract_iff_parts(self, lowered_text: str) -> tuple[str, str] | None:
        if " if and only if " in lowered_text:
            left, right = lowered_text.split(" if and only if ", 1)
            return self._strip_universal_prefix(left.strip(" .")), self._strip_universal_prefix(right.strip(" ."))
        if " iff " in lowered_text:
            left, right = lowered_text.split(" iff ", 1)
            return self._strip_universal_prefix(left.strip(" .")), self._strip_universal_prefix(right.strip(" ."))
        return None

    def _symbolize_conjunctive_text(self, clause_text: str, variable_names: list[str]) -> list[str]:
        parts = [part.strip() for part in clause_text.split(" and ") if part.strip()]
        results: list[str] = []
        for part in parts:
            symbolic = self._symbolize_clause_text(part, variable_names)
            if symbolic is not None:
                results.append(symbolic)
        return results

    def _symbolize_clause_text(self, clause_text: str, variable_names: list[str]) -> str | None:
        text = self._strip_universal_prefix(clause_text.strip(" ."))

        if " if and only if " in text or " iff " in text:
            iff_parts = self._extract_iff_parts(text)
            if iff_parts is None:
                return None
            left_symbolic = self._symbolize_clause_text(iff_parts[0], variable_names)
            right_symbolic = self._symbolize_clause_text(iff_parts[1], variable_names)
            if left_symbolic is not None and right_symbolic is not None:
                return f"{left_symbolic} ↔ {right_symbolic}"
            return None

        if " or " in text:
            parts = [part.strip() for part in text.split(" or ") if part.strip()]
            symbolic_parts = [self._symbolize_clause_text(part, variable_names) for part in parts]
            if all(part is not None for part in symbolic_parts):
                return " ∨ ".join(symbolic_parts)  # type: ignore[arg-type]
            return None

        for variable_name in variable_names:
            lowered_var = variable_name.lower()
            predicate_patterns = [
                (rf"{lowered_var} is not even", f"¬ Even {variable_name}"),
                (rf"{lowered_var} is not odd", f"¬ Odd {variable_name}"),
                (rf"{lowered_var} is not prime", f"¬ Prime {variable_name}"),
                (rf"{lowered_var} squared is even", f"Even ({variable_name} ^ 2)"),
                (rf"{lowered_var}\^2 is even", f"Even ({variable_name} ^ 2)"),
                (rf"{lowered_var} is even", f"Even {variable_name}"),
                (rf"{lowered_var} is odd", f"Odd {variable_name}"),
                (rf"{lowered_var} is prime", f"Prime {variable_name}"),
            ]
            for pattern, statement in predicate_patterns:
                if re.fullmatch(pattern, text):
                    return statement

            comparison_patterns = [
                (rf"{lowered_var} is greater than (\d+)", ">"),
                (rf"{lowered_var} is less than (\d+)", "<"),
                (rf"{lowered_var} is equal to (\d+)", "="),
                (rf"{lowered_var} is at least (\d+)", ">="),
                (rf"{lowered_var} is at most (\d+)", "<="),
                (rf"{lowered_var} greater than (\d+)", ">"),
                (rf"{lowered_var} less than (\d+)", "<"),
            ]
            for pattern, operator in comparison_patterns:
                match = re.fullmatch(pattern, text)
                if match:
                    return f"{variable_name} {operator} {match.group(1)}"

        equality_match = re.fullmatch(r"([a-z])\s*=\s*([a-z0-9_+\-\s^*()]+)", text)
        if equality_match:
            return f"{equality_match.group(1)} = {equality_match.group(2).strip()}"

        return None

    def _strip_universal_prefix(self, text: str) -> str:
        stripped = text.strip(" .,")
        patterns = [
            r"^(for every|for any|for all|every|all)\s+[a-z\s]+\s+([a-z])\s*,\s*",
            r"^(for every|for any|for all|every|all)\s+[a-z\s]+\s+([a-z])\s+",
            r"^(for every|for any|for all)\s+([a-z])\s*,\s*",
            r"^(for every|for any|for all)\s+([a-z])\s+",
        ]
        for pattern in patterns:
            updated = re.sub(pattern, "", stripped)
            if updated != stripped:
                return updated.strip(" .,")
        return stripped

    def _strip_leading_existential_binder(self, text: str) -> str:
        stripped = text.strip()
        if stripped.startswith("∃"):
            if ":" in stripped:
                return stripped.split(":", 1)[1].strip()
            if "," in stripped:
                return stripped.split(",", 1)[1].strip()

        lowered = stripped.lower()
        if lowered.startswith("exists "):
            if ":" in stripped:
                return stripped.split(":", 1)[1].strip()
            if "," in stripped:
                return stripped.split(",", 1)[1].strip()

        return stripped

    def _extract_json_object(self, text: str) -> str:
        start = text.find("{")
        end = text.rfind("}")
        if start == -1 or end == -1 or end <= start:
            raise ValueError(f"Model did not return a valid JSON object: {text}")
        return text[start : end + 1]

    def _extract_json_array(self, text: str) -> str:
        start = text.find("[")
        end = text.rfind("]")
        if start == -1 or end == -1 or end <= start:
            raise ValueError(f"Model did not return a valid JSON array: {text}")
        return text[start : end + 1]

    def _clean_json_text(self, text: str) -> str:
        return text.replace("\\(", "(").replace("\\)", ")")

    def _normalize_statement_spacing(self, text: str) -> str:
        normalized = " ".join(text.split())
        normalized = normalized.replace("( ", "(").replace(" )", ")")
        normalized = normalized.replace(" ^ ", " ^ ")
        normalized = normalized.replace(" + ", " + ")
        normalized = normalized.replace(" * ", " * ")
        normalized = normalized.replace(" → ", " → ")
        normalized = normalized.replace(" -> ", " -> ")
        return normalized

    def _normalize_symbolic_statement(self, text: str) -> str:
        normalized = self._normalize_statement_spacing(text.strip())
        normalized = normalized.replace("forall", "∀")
        normalized = normalized.replace("exists_unique", "∃!")
        normalized = normalized.replace("exists unique", "∃!")
        normalized = normalized.replace("exists", "∃")
        normalized = normalized.replace("->", "→")
        return self._normalize_nested_quantifier_syntax(normalized)

    def _normalize_nested_quantifier_syntax(self, text: str) -> str:
        normalized = text
        quantifier_patterns = [
            ("∃!", r"∃!\s*([a-zA-Z][A-Za-z0-9_]*)\s*∈\s*([A-Za-zℕℤℝℚ]+)\s*:\s*(.+)"),
            ("∃", r"∃\s*([a-zA-Z][A-Za-z0-9_]*)\s*∈\s*([A-Za-zℕℤℝℚ]+)\s*:\s*(.+)"),
            ("∀", r"∀\s*([a-zA-Z][A-Za-z0-9_]*)\s*∈\s*([A-Za-zℕℤℝℚ]+)\s*:\s*(.+)"),
        ]

        changed = True
        while changed:
            changed = False
            for quantifier, pattern in quantifier_patterns:
                match = re.fullmatch(pattern, normalized)
                if not match:
                    continue
                variable_name, raw_type, body = match.groups()
                lean_type = self._canonicalize_type_name(raw_type)
                normalized = f"{quantifier} {variable_name} : {lean_type}, {body.strip()}"
                changed = True
                break

        return normalized

    def _canonicalize_structured_statement(self, text: str) -> str:
        text = self._normalize_symbolic_statement(text)
        text = text.replace("Nat", "ℕ").replace("Int", "ℤ").replace("Real", "ℝ").replace("Rat", "ℚ")
        text = self._strip_redundant_parens(text)
        text = re.sub(r"\s+", " ", text)
        return text.strip()

    def _canonicalize_type_name(self, type_name: str) -> str:
        normalized = type_name.strip()
        type_map = {
            "natural": "Nat",
            "naturalnumber": "Nat",
            "naturalnumbers": "Nat",
            "nat": "Nat",
            "integer": "Int",
            "integers": "Int",
            "int": "Int",
            "real": "Real",
            "reals": "Real",
            "realnumber": "Real",
            "realnumbers": "Real",
            "rat": "Rat",
            "rational": "Rat",
            "rationals": "Rat",
            "prop": "Prop",
        }
        return type_map.get(normalized.lower().replace(" ", ""), normalized)

    def _canonicalize_quantifier_name(self, quantifier: str) -> str:
        quantifier_map = {
            "∀": "forall",
            "forall": "forall",
            "for all": "forall",
            "exists": "exists",
            "∃": "exists",
            "∃!": "exists_unique",
            "exists_unique": "exists_unique",
            "exists unique": "exists_unique",
        }
        return quantifier_map.get(quantifier.strip().lower(), quantifier.strip().lower())

    def _normalize_hypothesis_name(self, name: str, statement: str) -> str:
        cleaned = name.strip()
        if not cleaned or " " in cleaned:
            predicate_prefix = statement.strip().split(" ", maxsplit=1)[0]
            predicate_prefix = "".join(ch for ch in predicate_prefix if ch.isalnum())
            return predicate_prefix.lower() or "h"
        return cleaned

    def _extract_statement_identifiers(self, statement: str) -> set[str]:
        raw_identifiers = set(re.findall(r"[A-Za-z_][A-Za-z0-9_]*", statement))
        ignored = {"Even", "Odd", "Prime", "Nat", "Int", "Real", "Rat", "Prop", "forall", "exists"}
        return {identifier for identifier in raw_identifiers if identifier not in ignored}

    def _is_structured_candidate_usable(self, structured: StructuredTheorem) -> bool:
        if not structured.variables or not structured.conclusion.strip():
            return False
        if not self._variables_have_supported_types(structured.variables):
            return False
        if not self._quantifiers_are_supported(structured.quantifiers):
            return False
        if not self._statement_uses_only_declared_variables(structured.conclusion, structured.variables):
            return False
        if not self._is_symbolic_statement_usable(structured.conclusion):
            return False

        for hypothesis in structured.hypotheses:
            if not self._statement_uses_only_declared_variables(hypothesis.statement, structured.variables):
                return False
            if not self._is_symbolic_statement_usable(hypothesis.statement):
                return False

        return True

    def _variables_have_supported_types(self, variables) -> bool:
        allowed = {"Nat", "Int", "Real", "Rat", "Prop"}
        return all(self._canonicalize_type_name(variable.type) in allowed for variable in variables)

    def _is_symbolic_statement_usable(self, statement: str) -> bool:
        statement = statement.strip()
        lower = statement.lower()

        if statement.startswith("∀ ") or lower.startswith("forall "):
            return False
        if statement.startswith("∃ ") or lower.startswith("exists "):
            return False
        if lower.startswith("if ") and " then " in lower:
            return False

        bad_phrases = [" is even", " is odd", " is prime", "square of", "cube of", "the square", " then "]
        if any(phrase in lower for phrase in bad_phrases):
            return False
        if "= Even" in statement or "= Odd" in statement or "= Prime" in statement:
            return False
        if re.search(r"\b[a-zA-Z_][A-Za-z0-9_]*\s*:\s*(Nat|Int|Real|Rat|Prop)\b", statement):
            return False
        if re.search(r"\b(even_|odd_|prime_|condition_|comparison_|n_squared|m_squared)\w*\b", lower):
            return False

        allowed_markers = ["Even", "Odd", "Prime", "^", ">", "<", "=", "∣", "+", "*", "(", "∨", "∧", "¬", "↔"]
        return any(marker in statement for marker in allowed_markers)

    def _quantifiers_are_supported(self, quantifiers: list[str]) -> bool:
        allowed = {"forall", "exists", "exists_unique"}
        return all(self._canonicalize_quantifier_name(quantifier) in allowed for quantifier in quantifiers)

    def _statement_uses_only_declared_variables(self, statement: str, variables) -> bool:
        declared_names = {variable.name for variable in variables}
        declared_names.update(self._extract_locally_quantified_names(statement))
        identifiers = self._extract_statement_identifiers(statement)
        return identifiers.issubset(declared_names)

    def _extract_locally_quantified_names(self, statement: str) -> set[str]:
        matches = re.findall(
            r"(?:∀|∃|∃!|forall|exists|exists_unique)\s+([A-Za-z_][A-Za-z0-9_]*)\s*(?::\s*[A-Za-zℕℤℝℚ]+)?\s*,",
            statement,
        )
        return set(matches)

    def _canonicalize_rendered_candidate(self, structured: StructuredTheorem, state) -> str:
        binder = self._canonicalize_binder(self._render_binder(structured, state))
        proposition = self._canonicalize_proposition(self._render_proposition(structured, state))
        return f"{binder} || {proposition}"

    def _canonicalize_binder(self, binder: str) -> str:
        return binder.replace("Nat", "ℕ").replace("Int", "ℤ").replace("Real", "ℝ").replace("Rat", "ℚ").strip()

    def _canonicalize_proposition(self, proposition: str) -> str:
        text = proposition.strip()
        text = text.replace("forall", "∀").replace("->", "→")
        text = text.replace("Nat", "ℕ").replace("Int", "ℤ").replace("Real", "ℝ").replace("Rat", "ℚ")
        text = self._strip_redundant_parens(text)
        return re.sub(r"\s+", " ", text).strip()

    def _strip_redundant_parens(self, text: str) -> str:
        parts = self._split_canonical_arrow(text)
        cleaned_parts = [self._strip_outer_parens(part.strip()) for part in parts]
        return " → ".join(cleaned_parts)

    def _split_canonical_arrow(self, text: str) -> list[str]:
        depth = 0
        pieces: list[str] = []
        current: list[str] = []
        i = 0

        while i < len(text):
            ch = text[i]
            if ch == "(":
                depth += 1
            elif ch == ")":
                depth -= 1

            if depth == 0 and text[i:i + 1] == "→":
                pieces.append("".join(current).strip())
                current = []
                i += 1
                continue

            if depth == 0 and text[i:i + 2] == "->":
                pieces.append("".join(current).strip())
                current = []
                i += 2
                continue

            current.append(ch)
            i += 1

        pieces.append("".join(current).strip())
        return pieces

    def _strip_outer_parens(self, text: str) -> str:
        while text.startswith("(") and text.endswith(")"):
            inner = text[1:-1].strip()
            if not inner or not self._parens_wrap_entire_text(text):
                break
            text = inner
        return text

    def _parens_wrap_entire_text(self, text: str) -> bool:
        depth = 0
        for index, ch in enumerate(text):
            if ch == "(":
                depth += 1
            elif ch == ")":
                depth -= 1
                if depth == 0 and index != len(text) - 1:
                    return False
        return depth == 0
