from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, HTTPException, Request, status
from pymongo.errors import DuplicateKeyError

from server.api.deps import AppSettings, Db
from server.models.user import LoginRequest, RegisterRequest, TokenResponse
from server.security import DUMMY_HASH, create_access_token, hash_password, verify_password

router = APIRouter(prefix="/api/auth", tags=["auth"])

MAX_FAILED_LOGINS = 5
LOCK_TIME = timedelta(minutes=15)


@router.post("/register", response_model=TokenResponse, status_code=status.HTTP_201_CREATED)
def register(body: RegisterRequest, db: Db, settings: AppSettings) -> TokenResponse:
    try:
        result = db.users.insert_one(
            {
                "name": body.name,
                "email": body.email,
                "password_hash": hash_password(body.password),
                "created_at": datetime.now(UTC),
            }
        )
    except DuplicateKeyError:
        raise HTTPException(status.HTTP_409_CONFLICT, "Email is already registered") from None
    return TokenResponse(access_token=create_access_token(str(result.inserted_id), settings))


@router.post("/login", response_model=TokenResponse)
def login(body: LoginRequest, request: Request, db: Db, settings: AppSettings) -> TokenResponse:
    # Counted per email and address, so a stranger cannot lock the real owner out.
    who = f"{body.email}|{request.client.host if request.client else ''}"
    recent = {"who": who, "at": {"$gt": datetime.now(UTC) - LOCK_TIME}}
    if db.login_failures.count_documents(recent) >= MAX_FAILED_LOGINS:
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS,
            "Too many wrong passwords. Try again in 15 minutes.",
        )
    user = db.users.find_one({"email": body.email})
    password_ok = verify_password(body.password, user["password_hash"] if user else DUMMY_HASH)
    if user is None or not password_ok:
        db.login_failures.insert_one({"who": who, "at": datetime.now(UTC)})
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Wrong email or password")
    db.login_failures.delete_many({"who": who})
    return TokenResponse(access_token=create_access_token(str(user["_id"]), settings))
