from __future__ import annotations

from pathlib import Path

from app.models.schemas import VerificationRequest, VerificationResponse


class LeanRunnerError(RuntimeError):
    pass


class LeanRunner:
    def __init__(self) -> None:
        repo_root = Path(__file__).resolve().parents[3]
        self.workspace_dir = repo_root / "lean-sandbox" / "projects"

    def verify(self, payload: VerificationRequest) -> VerificationResponse:
        if not self.workspace_dir.exists():
            raise LeanRunnerError(
                f"Lean workspace not found at {self.workspace_dir}"
            )

        from app.services.lean_process import execute
        result = execute(payload.code, self.workspace_dir, payload.filename)

        return VerificationResponse(
            success=result.returncode == 0,
            exit_code=result.returncode,
            stdout=result.stdout,
            stderr=result.stderr,
        )
