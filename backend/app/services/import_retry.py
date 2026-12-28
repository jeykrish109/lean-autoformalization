"""Gate the existing broad Mathlib retry without modifying diagnostics."""
import re


def should_retry_import(code: str, result) -> bool:
    if result.returncode != 1:
        return False
    imports = re.findall(r"(?m)^[ \t]*import[ \t]+([^/\n]+)", code)
    modules = {m for line in imports for m in line.split()}
    if "Mathlib" in modules or not any(m.startswith("Mathlib.") for m in modules):
        return False
    output = "\n".join(str(x or "") for x in (result.stdout, result.stderr)).lower()
    if "unknown module prefix 'mathlib'" in output:
        return False
    # Missing notation can also produce syntax errors. Leave those eligible.
    if re.search(r"unexpected token '(?:,|:|∃|∀)'", output):
        return False
    return any(msg in output for msg in (
        "unknown identifier", "unknown constant", "unknown namespace",
        "unknown tactic", "unknown module", "unknown notation", "unknown field",
        "lean.unknownidentifier", "function expected at", "failed to synthesize",
        "synthinstancefailed", "invalid field", "unexpected token", "expected token",
        "object file", "no such file or directory",
    ))
