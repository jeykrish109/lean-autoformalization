from fastapi import APIRouter, HTTPException


from app.models.schemas import TranslationRequest, TranslationResponse
from app.services.translator import Translator

router = APIRouter()
translator = Translator()


@router.post("/translate", response_model = TranslationResponse)
def translate(payload: TranslationRequest):
    try:
        return translator.translate(payload)
    except Exception as e:
        raise HTTPException(status_code = 500, detail = str(e)) from e