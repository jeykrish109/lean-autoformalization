from fastapi import APIRouter, Request, HTTPException
from app.models.schemas import TranslationRequest, TranslationResponse
from app.services.hybrid import DirectGenerator, direct_candidate

router = APIRouter()


@router.post("/translate", response_model=TranslationResponse)
def translate(payload: TranslationRequest, request: Request):
    if payload.proof_sketch:
        raise HTTPException(422, "Translation accepts statements only")
    engine = request.app.state.engine
    raw = DirectGenerator(engine.tokenizer, engine.model).generate(payload.theorem)
    try:
        return TranslationResponse(lean_code=direct_candidate(raw))
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
