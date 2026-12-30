from pymongo import MongoClient
from pymongo.database import Database

from server.config import Settings
from server.services.cache import COLLECTIONS

DEFAULT_DB_NAME = "ai_trip_planner"


def connect(settings: Settings) -> tuple[MongoClient, Database]:
    """Open the MongoDB client. Fails fast if the server is not reachable."""
    client: MongoClient = MongoClient(
        settings.mongodb_uri, serverSelectionTimeoutMS=5000, tz_aware=True
    )
    client.admin.command("ping")
    return client, client.get_default_database(default=DEFAULT_DB_NAME)


def create_indexes(db: Database) -> None:
    db.users.create_index("email", unique=True)
    db.trips.create_index("user_id")
    db.conversations.create_index("trip_id")
    db.login_failures.create_index("who")
    db.login_failures.create_index("at", expireAfterSeconds=900)
    for name in COLLECTIONS:
        db[name].create_index("expires_at", expireAfterSeconds=0)
