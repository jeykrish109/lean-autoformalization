import re
import subprocess
from tempfile import TemporaryDirectory
from dataclasses import dataclass
from collections import defaultdict
from bisect import bisect_right
from pathlib import Path
from dataclasses import dataclass
from collections import defaultdict

@dataclass(frozen=True)
class BatchEntry:
    candidate_index: int
    original_code: str
    declaration: str
    imports: tuple[str, ...]


@dataclass(frozen=True)
class SourceRange:
    candidate_index: int
    start_line: int
    end_line: int


@dataclass(frozen=True)
class CompilationBatch:
    source: str
    entries: list[BatchEntry]
    source_ranges: list[SourceRange]

@dataclass(frozen=True)
class CompilerDiagnostic:
    filename: str
    line: int
    column: int
    severity: str
    message: str
    candidate_index: int | None

@dataclass(frozen=True)
class BatchCompilationResult:
    results: dict[int, subprocess.CompletedProcess[str]]
    fallback_indices: set[int]


class BatchCompiler:

    DIAGNOSTIC_PATTERN = re.compile(
        r"^(?P<filename>.+?\.lean):"
        r"(?P<line>\d+):"
        r"(?P<column>\d+):\s*"
        r"(?P<severity>error|warning|info):\s*"
        r"(?P<message>.*)$"
    )

    def parse_candidate(
        self,
        candidate_index: int,
        code: str,
    ) -> BatchEntry:

        imports = []
        declaration_lines = []

        for line in code.splitlines():
            stripped = line.strip()

            if stripped.startswith("import "):
                imports.append(stripped)
            else:
                declaration_lines.append(line)

        declaration = "\n".join(
            declaration_lines
        ).strip()

        if not declaration:
            raise ValueError(
                f"Empty declaration for candidate {candidate_index}"
            )
        return BatchEntry(
                    candidate_index=candidate_index,
                    original_code=code,
                    declaration=declaration,
                    imports=tuple(dict.fromkeys(imports)),
                )

    def group_candidates(
        self,
        candidates: list[str],
    ) -> dict[tuple[str, ...], list[BatchEntry]]:

        groups: dict[
            tuple[str, ...],
            list[BatchEntry]
        ] = defaultdict(list)

        for index, code in enumerate(candidates, start=1):

            entry = self.parse_candidate(
                index,
                code,
            )

            groups[entry.imports].append(entry)

        return dict(groups)
    
    def build_batch(
        self,
        entries: list[BatchEntry],
    ) -> CompilationBatch:

        if not entries:
            raise ValueError("Cannot build an empty batch")

        imports = entries[0].imports

        if any(entry.imports != imports for entry in entries):
            raise ValueError("Incompatible candidate imports")

        lines = list(imports)
        lines.append("")

        source_ranges = []

        for entry in entries:

            start_line = len(lines) + 1

            declaration_lines = (
                entry.declaration.splitlines()
            )

            lines.extend(declaration_lines)

            end_line = len(lines)

            source_ranges.append(
                SourceRange(
                    candidate_index=entry.candidate_index,
                    start_line=start_line,
                    end_line=end_line,
                )
            )

            lines.append("")

        return CompilationBatch(
            source="\n".join(lines),
            entries=entries,
            source_ranges=source_ranges,
        )

    def find_candidate_index(
        self,
        line: int,
        source_ranges: list[SourceRange],
        start_lines: list[int],
    ) -> int | None:

        position = bisect_right(start_lines, line) - 1

        if position < 0:
            return None

        source_range = source_ranges[position]

        if source_range.start_line <= line <= source_range.end_line:
            return source_range.candidate_index

        return None

    def parse_diagnostics(
        self,
        output: str,
        source_ranges: list[SourceRange],
        batch_filename: str,
    ) -> list[CompilerDiagnostic]:

        diagnostics = []

        start_lines = [
            source_range.start_line
            for source_range in source_ranges
        ]

        current_match = None
        message_lines = []

        def flush_diagnostic():

            if current_match is None:
                return

            filename = current_match.group("filename")
            line = int(current_match.group("line"))
            column = int(current_match.group("column"))
            severity = current_match.group("severity")

            candidate_index = None

            if Path(filename).name == Path(batch_filename).name:
                candidate_index = self.find_candidate_index(
                    line,
                    source_ranges,
                    start_lines,
                )

            diagnostics.append(
                CompilerDiagnostic(
                    filename=filename,
                    line=line,
                    column=column,
                    severity=severity,
                    message="\n".join(message_lines).strip(),
                    candidate_index=candidate_index,
                )
            )

        for line in output.splitlines():

            match = self.DIAGNOSTIC_PATTERN.match(line)

            if match:
                flush_diagnostic()
                current_match = match
                message_lines = [match.group("message")]

            elif current_match is not None:
                message_lines.append(line)

        flush_diagnostic()

        return diagnostics

    def format_diagnostic(
        self,
        diagnostic: CompilerDiagnostic,
    ) -> str:

        return (
            f"{diagnostic.filename}:"
            f"{diagnostic.line}:"
            f"{diagnostic.column}: "
            f"{diagnostic.severity}: "
            f"{diagnostic.message}"
        )

    def reconstruct_results(
        self,
        batch: CompilationBatch,
        completed: subprocess.CompletedProcess[str],
        batch_filename: str,
    ) -> BatchCompilationResult:

        output = (
            completed.stdout
            + "\n"
            + completed.stderr
        )

        diagnostics = self.parse_diagnostics(
            output,
            batch.source_ranges,
            batch_filename,
        )

        grouped_diagnostics: dict[
            int,
            list[CompilerDiagnostic]
        ] = defaultdict(list)

        results = {}
        fallback_indices = set()

        all_indices = {
            entry.candidate_index
            for entry in batch.entries
        }

        global_error = any(
            diagnostic.severity == "error"
            and diagnostic.candidate_index is None
            for diagnostic in diagnostics
        )

        if global_error:
            return BatchCompilationResult(
                results={},
                fallback_indices=all_indices,
            )

        for diagnostic in diagnostics:

            if diagnostic.candidate_index is not None:
                grouped_diagnostics[
                    diagnostic.candidate_index
                ].append(diagnostic)

        for entry in batch.entries:

            index = entry.candidate_index

            candidate_diagnostics = (
                grouped_diagnostics.get(index, [])
            )

            has_error = any(
                diagnostic.severity == "error"
                for diagnostic in candidate_diagnostics
            )

            if completed.returncode != 0 or has_error:
                fallback_indices.add(index)
                continue

            candidate_output = "\n".join(
                self.format_diagnostic(diagnostic)
                for diagnostic in candidate_diagnostics
            )

            results[index] = subprocess.CompletedProcess(
                args=completed.args,
                returncode=0,
                stdout=candidate_output,
                stderr="",
            )

        return BatchCompilationResult(
            results=results,
            fallback_indices=fallback_indices,
        )

    def execute_source(
        self,
        source: str,
        workspace_dir: Path,
        filename: str,
        timeout: float = 120.0,
    ) -> subprocess.CompletedProcess[str]:

        workspace_dir = workspace_dir.resolve()

        with TemporaryDirectory(
            dir=workspace_dir,
            prefix="lean_batch_",
        ) as temporary_dir:

            source_path = Path(temporary_dir) / filename

            source_path.write_text(
                source,
                encoding="utf-8",
            )

            relative_path = source_path.relative_to(
                workspace_dir
            )

            command = [
                "lake",
                "env",
                "lean",
                str(relative_path),
            ]

            try:
                return subprocess.run(
                    command,
                    cwd=workspace_dir,
                    capture_output=True,
                    text=True,
                    timeout=timeout,
                    check=False,
                )

            except subprocess.TimeoutExpired:
                return subprocess.CompletedProcess(
                    args=command,
                    returncode=124,
                    stdout="",
                    stderr=(
                        f"Lean compilation timed out "
                        f"after {timeout} seconds."
                    ),
                )
            
    def execute_batch(
        self,
        batch: CompilationBatch,
        workspace_dir: Path,
        timeout: float = 120.0,
    ) -> BatchCompilationResult:

        filename = "VerificationBatch.lean"

        completed = self.execute_source(
            source=batch.source,
            workspace_dir=workspace_dir,
            filename=filename,
            timeout=timeout,
        )

        return self.reconstruct_results(
            batch,
            completed,
            filename,
        )

    def compile_candidates(
        self,
        candidates: list[str],
        workspace_dir: Path,
        timeout: float = 120.0,
    ) -> dict[int, subprocess.CompletedProcess[str]]:

        groups = self.group_candidates(candidates)

        results = {}

        for imports, entries in groups.items():

            print(
                f"[BATCH] Candidates: {len(entries)} | "
                f"Imports: {imports}",
                flush=True,
            )

            if len(entries) == 1:

                entry = entries[0]

                results[entry.candidate_index] = (
                    self.execute_source(
                        source=entry.original_code,
                        workspace_dir=workspace_dir,
                        filename=(
                            f"Candidate{entry.candidate_index}.lean"
                        ),
                        timeout=timeout,
                    )
                )

                continue

            batch = self.build_batch(entries)

            batch_result = self.execute_batch(
                batch,
                workspace_dir,
                timeout,
            )

            results.update(batch_result.results)

            for entry in entries:

                index = entry.candidate_index

                if index not in batch_result.fallback_indices:
                    continue

                print(
                    f"[BATCH FALLBACK] Candidate {index}",
                    flush=True,
                )

                results[index] = self.execute_source(
                    source=entry.original_code,
                    workspace_dir=workspace_dir,
                    filename=f"Candidate{index}.lean",
                    timeout=timeout,
                )

        return results