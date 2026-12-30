from contextlib import asynccontextmanager

import httpx
from fastapi import FastAPI, HTTPException, status
from fastapi.middleware.cors import CORSMiddleware
from pymongo.errors import PyMongoError

from server.ai.llm_service import LLMService
from server.api import auth, places, transport, trips, users
from server.api.deps import Db
from server.config import get_settings
from server.database.mongo import connect, create_indexes


@asynccontextmanager
async def lifespan(app: FastAPI):
    client, db = connect(get_settings())
    create_indexes(db)
    app.state.db = db
    with httpx.Client(timeout=get_settings().llm_timeout_seconds) as http:
        app.state.http = http
        app.state.llm = LLMService(get_settings(), http)
        yield
    client.close()


app = FastAPI(title="YatraMitra API", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=[get_settings().frontend_url.rstrip("/")],
    allow_methods=["*"],
    allow_headers=["*"],
)
app.include_router(auth.router)
app.include_router(users.router)
app.include_router(trips.router)
app.include_router(places.router)
app.include_router(transport.router)


@app.get("/health")
def health(db: Db) -> dict[str, str]:
    try:
        db.command("ping")
    except PyMongoError:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "Database unreachable") from None
    return {"status": "ok"}
