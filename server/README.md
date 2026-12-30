# YatraMitra server

Needs `uv` and MongoDB running on `localhost:27017`.

1. Copy `.env.example` to `.env` (skip if you already have one) and set `JWT_SECRET_KEY`.
2. `uv sync`
3. `uv run server` starts the API on http://127.0.0.1:8000 (interactive docs at `/docs`).
4. `uv run pytest` runs the tests against a temporary database.

| Method | Path | Purpose |
| :--- | :--- | :--- |
| GET | `/health` | Server and database check |
| POST | `/api/auth/register` | Create an account, returns a token |
| POST | `/api/auth/login` | Returns a token |
| GET | `/api/users/profile` | Logged-in user (`Authorization: Bearer <token>`) |
| POST | `/api/trips/parse-prompt` | Turn a typed request into trip details and list what is missing |
| POST | `/api/trips/generate` | Plan a trip: days, transport, hotels, budget, warnings |
| GET | `/api/trips`, `/api/trips/{id}` | Your saved trips |
| GET, POST | `/api/trips/{id}/chat` | Change a plan by typing, and see earlier messages |
| GET | `/api/places/search?destination=` | Attractions and hotels |
| GET | `/api/places/weather?destination=&start=&end=` | Forecast, up to 16 days ahead |
| POST | `/api/places/travel-times` | Road times between up to 10 points |
| GET | `/api/transport/flights?source=&destination=&day=` | Recent flight fares |
| GET | `/api/transport/trains?source=&destination=&day=` | Direct trains |
| GET | `/api/transport/buses?source=&destination=&day=` | Direct buses |

## Timetable data

Put these in `data/` (not in Git), then run `uv run python scripts/import_timetables.py`.

- `stations.json`, `trains.json`: https://github.com/prasenjit-27/Indian-Railway-Data (MIT)
- `bus_<state>.zip`: GTFS feeds from https://github.com/reclaimchennai/India_GTFS
  (unofficial, no licence stated)
