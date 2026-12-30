"""Save API replies in MongoDB so repeat searches do not use up free limits."""

from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any

from pymongo.database import Database

COLLECTIONS = ("geocode_cache", "search_logs", "travel_times", "transport_searches")


def get_cached(db: Database, collection: str, key: str) -> Any:
    now = datetime.now(UTC)
    # MongoDB removes expired documents only about once a minute, so check here too.
    found = db[collection].find_one(
        {"_id": key, "$or": [{"expires_at": None}, {"expires_at": {"$gt": now}}]}
    )
    return found["value"] if found else None


def put_cached(db: Database, collection: str, key: str, value: Any, ttl: timedelta | None) -> None:
    """ttl=None keeps the value permanently."""
    document: dict[str, Any] = {"_id": key, "value": value}
    if ttl:
        document["expires_at"] = datetime.now(UTC) + ttl
    db[collection].replace_one({"_id": key}, document, upsert=True)


def cached(
    db: Database, collection: str, key: str, ttl: timedelta | None, fetch: Callable[[], Any]
) -> Any:
    """Return the saved value, or call fetch() and save it. Errors and empty results
    are not saved, so a bad moment at the provider does not stick."""
    value = get_cached(db, collection, key)
    if value is None:
        value = fetch()
        if value:
            put_cached(db, collection, key, value, ttl)
    return value
