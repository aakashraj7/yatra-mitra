from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, status

from server.ai.extractor import extract_trip, merge, missing_fields, today_in_india
from server.ai.llm_service import LLMError, LLMService
from server.api.deps import CurrentUser
from server.models.trip import ParsePromptRequest, ParsePromptResponse

router = APIRouter(prefix="/api/trips", tags=["trips"])


def get_llm(request: Request) -> LLMService:
    return request.app.state.llm


@router.post("/parse-prompt", response_model=ParsePromptResponse)
def parse_prompt(
    body: ParsePromptRequest,
    user: CurrentUser,
    llm: Annotated[LLMService, Depends(get_llm)],
) -> ParsePromptResponse:
    today = today_in_india()
    try:
        extracted, model = extract_trip(llm, body.prompt, today)
    except LLMError:
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE,
            "The AI service is unavailable. Try again, or use the form.",
        ) from None
    if extracted.outside_india:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, "Only trips within India are supported"
        )
    trip = merge(body.known, extracted, today)
    return ParsePromptResponse(trip=trip, missing_fields=missing_fields(trip), model_used=model)
