from fastapi import APIRouter, HTTPException

from app.models.schemas import VerificationRequest, VerificationResponse
from app.services.lean_runner import LeanRunner, LeanRunnerError


router = APIRouter()
runner = LeanRunner()


@router.post("/verify", response_model=VerificationResponse)
def verify_proof(payload: VerificationRequest) -> VerificationResponse:
    try:
        return runner.verify(payload)
    except LeanRunnerError as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc
