from datetime import UTC, datetime
from typing import Annotated

from bson import ObjectId
from fastapi import APIRouter, Depends, HTTPException, Request, status

from server.ai.extractor import extract_trip, merge, missing_fields, today_in_india
from server.ai.llm_service import LLMError, LLMService
from server.api.deps import AppSettings, CurrentUser, Db
from server.api.places import Http
from server.models.trip import ParsePromptRequest, ParsePromptResponse, TripDetails
from server.optimization.planner import PlanError, plan_trip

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


def _public(document: dict) -> dict:
    return {
        "id": str(document["_id"]),
        "trip": document["trip"],
        "plan": document["plan"],
        "created_at": document["created_at"],
    }


@router.post("/generate", status_code=status.HTTP_201_CREATED)
def generate(
    body: TripDetails,
    user: CurrentUser,
    db: Db,
    http: Http,
    settings: AppSettings,
    llm: Annotated[LLMService, Depends(get_llm)],
) -> dict:
    if missing := missing_fields(body):
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, f"Still needed: {', '.join(missing)}"
        )
    today = today_in_india()
    if body.start_date is None or body.start_date < today:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, "Choose a start date from today onwards"
        )
    if body.end_date and not 0 <= (body.end_date - body.start_date).days < 14:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Trips can be 1 to 14 days")
    if not body.end_date and body.duration_days > 14:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Trips can be 1 to 14 days")
    try:
        plan = plan_trip(db, http, settings, llm, body)
    except PlanError as error:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(error)) from None
    document = {
        "user_id": user["_id"],
        "trip": body.model_dump(mode="json"),
        "plan": plan,
        "created_at": datetime.now(UTC),
    }
    db.trips.insert_one(document)
    return _public(document)


@router.get("")
def list_trips(user: CurrentUser, db: Db) -> list[dict]:
    found = db.trips.find({"user_id": user["_id"]}, {"trip": 1, "created_at": 1})
    return [
        {"id": str(t["_id"]), "trip": t["trip"], "created_at": t["created_at"]}
        for t in found.sort("created_at", -1).limit(50)
    ]


@router.get("/{trip_id}")
def get_trip(trip_id: str, user: CurrentUser, db: Db) -> dict:
    found = None
    if ObjectId.is_valid(trip_id):
        found = db.trips.find_one({"_id": ObjectId(trip_id), "user_id": user["_id"]})
    if found is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Trip not found")
    return _public(found)
