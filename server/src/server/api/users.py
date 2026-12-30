from fastapi import APIRouter

from server.api.deps import CurrentUser
from server.models.user import UserProfile

router = APIRouter(prefix="/api/users", tags=["users"])


@router.get("/profile", response_model=UserProfile)
def profile(user: CurrentUser) -> UserProfile:
    return UserProfile(
        id=str(user["_id"]),
        name=user["name"],
        email=user["email"],
        created_at=user["created_at"],
    )
