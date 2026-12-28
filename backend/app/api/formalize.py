from fastapi import APIRouter, HTTPException
from app.services.formalizer import Formalizer

from app.models.schemas import FormalizeRequest, FormalizeResponse

router = APIRouter()
formalizer = Formalizer()

@router.post("/formalize", response_model = FormalizeResponse)
def formalize(payload: FormalizeRequest) -> FormalizeResponse:
    try:
        return formalizer.formalize(payload)
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e)) from e
    
