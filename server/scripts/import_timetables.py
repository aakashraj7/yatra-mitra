"""Load the files in data/ into MongoDB. Replaces any timetables already there.

    uv run python scripts/import_timetables.py          # the database in .env
    uv run python scripts/import_timetables.py --local  # a throwaway size check
"""

import sys
from pathlib import Path

from pymongo import MongoClient

from server.config import get_settings
from server.database.mongo import connect
from server.services.timetable_import import import_buses, import_trains

FOLDER = Path(__file__).resolve().parent.parent / "data"
COLLECTIONS = ("stations", "trains", "bus_stops", "bus_timetables")


def main() -> None:
    local = "--local" in sys.argv
    if local:
        client = MongoClient("mongodb://localhost:27017")
        db = client["yatra_mitra_sizecheck"]
    else:
        client, db = connect(get_settings())
    import_trains(db, FOLDER)
    import_buses(db, FOLDER)
    for name in COLLECTIONS:
        stats = db.command("collStats", name)
        size = (stats["size"] + stats["totalIndexSize"]) / 1e6
        print(f"{name}: {stats['count']} documents, {size:.1f} MB")
    total = db.command("dbStats")
    print(f"whole database: {(total['dataSize'] + total['indexSize']) / 1e6:.1f} MB")
    if local:
        client.drop_database(db.name)
    client.close()


if __name__ == "__main__":
    main()
