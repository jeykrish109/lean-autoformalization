from fastapi import APIRouter, HTTPException

from app.models.schemas import ProveResponse,TranslationRequest, VerificationRequest
from app.services.lean_runner import LeanRunner
from app.services.translator import Translator

router = APIRouter()
translator = Translator()
runner = LeanRunner()

@router.post("/prove", response_model=ProveResponse)
def prove(payload: TranslationRequest) -> ProveResponse:
    try:
        translation = translator.translate(payload)
        verification = runner.verify(
            VerificationRequest(code=translation.lean_code)
        )

        return ProveResponse(
            lean_code=translation.lean_code,
            success=verification.success,
            exit_code=verification.exit_code,
            stdout=verification.stdout,
            stderr=verification.stderr,
        )
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e)) from e