import re


class LeanImportResolver:

    DEFAULT_IMPORT = "Mathlib"

    PARITY_IMPORT = "Mathlib.Algebra.Ring.Parity"

    NAT_IMPORT = "Mathlib.Data.Nat.Basic"

    SUPPORTED_IDENTIFIERS = {
        "Nat",
        "Even",
        "Odd",
        "True",
        "False",
        "forall",
        "exists",
    }

    def extract_identifiers(
        self,
        expression: str,
    ) -> set[str]:

        return set(
            re.findall(
                r"[A-Za-z_][A-Za-z0-9_]*",
                expression,
            )
        )

    def resolve(self, expression: str) -> str:

        identifiers = self.extract_identifiers(expression)

        if any(
            symbol in expression
            for symbol in ["ℝ", "ℤ", "ℚ"]
        ):
            return self.DEFAULT_IMPORT

        unsupported = {
            name
            for name in identifiers
            if name not in self.SUPPORTED_IDENTIFIERS
            and not (len(name) == 1 and name.islower())
        }

        if unsupported:
            return self.DEFAULT_IMPORT

        if identifiers & {"Even", "Odd"}:
            return self.PARITY_IMPORT

        if "ℕ" in expression or "Nat" in identifiers:
            return self.NAT_IMPORT

        return self.DEFAULT_IMPORT

    def render_import(self, expression: str) -> str:
        module = self.resolve(expression)

        imports = [f"import {module}"]

        if "∃!" in expression and module != "Mathlib":
            imports.append(
                "import Mathlib.Logic.ExistsUnique"
            )

        return "\n".join(imports)