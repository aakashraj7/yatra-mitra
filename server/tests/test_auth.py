import os
import uuid
from datetime import UTC, datetime, timedelta

# A throwaway database and key, set before the app reads its settings.
TEST_DB = f"yatra_mitra_test_{uuid.uuid4().hex[:8]}"
os.environ["MONGODB_URI"] = f"mongodb://localhost:27017/{TEST_DB}"
os.environ["JWT_SECRET_KEY"] = uuid.uuid4().hex * 2

import jwt
import pytest
from fastapi.testclient import TestClient
from pymongo import MongoClient

from server.api.trips import get_llm
from server.config import get_settings
from server.main import app

USER = {"name": "Test User", "email": "Test@Example.com", "password": "test-password-123"}


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as test_client:
        yield test_client
    with MongoClient(os.environ["MONGODB_URI"]) as mongo:
        mongo.drop_database(TEST_DB)


@pytest.fixture(scope="module")
def token(client):
    response = client.post("/api/auth/register", json=USER)
    assert response.status_code == 201
    return response.json()["access_token"]


def profile(client, token):
    return client.get("/api/users/profile", headers={"Authorization": f"Bearer {token}"})


def test_health(client):
    assert client.get("/health").json() == {"status": "ok"}


def test_profile_hides_password(client, token):
    body = profile(client, token).json()
    assert body["email"] == "test@example.com"
    assert set(body) == {"id", "name", "email", "created_at"}


def test_duplicate_email_is_rejected(client, token):
    again = {**USER, "email": "test@example.com"}
    assert client.post("/api/auth/register", json=again).status_code == 409


def test_login(client, token):
    good = {"email": "test@example.com", "password": USER["password"]}
    response = client.post("/api/auth/login", json=good)
    assert response.status_code == 200
    assert profile(client, response.json()["access_token"]).status_code == 200


@pytest.mark.parametrize(
    "email,password",
    [
        ("test@example.com", "wrong-password"),
        ("nobody@example.com", "test-password-123"),
        ("test@example.com", "x" * 100),
    ],
)
def test_bad_login(client, token, email, password):
    response = client.post("/api/auth/login", json={"email": email, "password": password})
    assert response.status_code == 401


@pytest.mark.parametrize(
    "change", [{"password": "short"}, {"password": "é" * 40}, {"email": "nope"}, {"name": "  "}]
)
def test_invalid_registration(client, change):
    body = {**USER, "email": "other@example.com", **change}
    assert client.post("/api/auth/register", json=body).status_code == 422


def test_bad_tokens(client, token):
    assert client.get("/api/users/profile").status_code == 401
    assert profile(client, "garbage").status_code == 401
    expired = jwt.encode(
        {"sub": "0" * 24, "exp": datetime.now(UTC) - timedelta(minutes=1)},
        get_settings().jwt_secret_key.get_secret_value(),
        algorithm="HS256",
    )
    assert profile(client, expired).status_code == 401


def test_parse_prompt(client, token):
    class FakeLLM:
        def generate_json(self, system, user, schema):
            return schema(destination="Ooty", outside_india="Paris" in user), "fake"

    app.dependency_overrides[get_llm] = FakeLLM
    try:
        headers = {"Authorization": f"Bearer {token}"}
        url = "/api/trips/parse-prompt"
        assert client.post(url, json={"prompt": "Ooty trip"}).status_code == 401
        body = client.post(url, json={"prompt": "Ooty trip"}, headers=headers).json()
        assert body["trip"]["destination"] == "Ooty"
        assert "budget" in body["missing_fields"]
        abroad = client.post(url, json={"prompt": "Paris trip"}, headers=headers)
        assert abroad.status_code == 422
    finally:
        app.dependency_overrides.clear()
