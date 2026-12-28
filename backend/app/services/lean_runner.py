from __future__ import annotations

from pathlib import Path
import subprocess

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

        proof_path = self.workspace_dir / payload.filename
        proof_path.write_text(payload.code, encoding="utf-8")

        result = subprocess.run(
            ["lake", "env", "lean", payload.filename],
            cwd=self.workspace_dir,
            capture_output=True,
            text=True,
            check=False,
        )

        return VerificationResponse(
            success=result.returncode == 0,
            exit_code=result.returncode,
            stdout=result.stdout,
            stderr=result.stderr,
        )
