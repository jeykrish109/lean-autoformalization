from fastapi import APIRouter, Request

from app.models.schemas import FormalizeRequest, FormalizeResponse

router = APIRouter()


@router.post("/formalize", response_model=FormalizeResponse)
def formalize(payload: FormalizeRequest, request: Request) -> FormalizeResponse:
    return request.app.state.engine.formalize(payload)
