from collections.abc import Iterator
from hashlib import sha256

import pytest
from fastapi.testclient import TestClient
from pydantic import HttpUrl
from redis import Redis

from url_shortener.app import app


TEST_REDIS_URL = "redis://localhost:6380/15"
TEST_BASE_URL = "http://testserver"


@pytest.fixture
def redis_db() -> Iterator[Redis]:
    with Redis.from_url(TEST_REDIS_URL, decode_responses=True) as db:
        db.flushdb()
        yield db


@pytest.fixture
def client(redis_db: Redis, monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    monkeypatch.setenv("REDIS_URL", TEST_REDIS_URL)
    monkeypatch.setenv("BASE_URL", TEST_BASE_URL)
    with TestClient(app, follow_redirects=False) as test_client:
        yield test_client


def test_create_and_get_link(client: TestClient) -> None:
    url = "https://example.org"
    normalized_url = str(HttpUrl(url))
    expected_code = sha256(normalized_url.encode("utf-8")).hexdigest()[:6]

    response = client.post("/links", json={"url": url})

    assert response.status_code == 201
    assert response.json() == {
        "code": expected_code,
        "short_url": f"{TEST_BASE_URL}/{expected_code}",
    }
    details = client.get(f"/links/{expected_code}")
    assert details.status_code == 200
    assert details.json() == {"code": expected_code, "url": normalized_url}


def test_redirect(client: TestClient) -> None:
    url = "https://example.org/path?query=value"
    created = client.post("/links", json={"url": url})
    assert created.status_code == 201

    response = client.get(f"/{created.json()['code']}")

    assert response.status_code == 307
    assert response.headers["Location"] == url


@pytest.mark.parametrize("payload", [{}, {"url": "example"}])
def test_invalid_input(client: TestClient, payload: dict[str, str]) -> None:
    response = client.post("/links", json=payload)

    assert response.status_code == 422


@pytest.mark.parametrize("path", ["/links/unknown-code", "/unknown-code"])
def test_unknown_code(client: TestClient, path: str) -> None:
    response = client.get(path)

    assert response.status_code == 404


def test_repeated_url(client: TestClient) -> None:
    payload = {"url": "https://example.org/repeated"}

    first = client.post("/links", json=payload)
    second = client.post("/links", json=payload)

    assert first.status_code == second.status_code == 201
    assert first.json() == second.json()


def test_collision(client: TestClient, redis_db: Redis) -> None:
    url = "https://example.org/collision"
    base_code = sha256(url.encode("utf-8")).hexdigest()[:6]
    original_url = "https://example.net/original"
    redis_db.set(f"link:{base_code}", original_url)

    response = client.post("/links", json={"url": url})

    assert response.status_code == 201
    code = response.json()["code"]
    assert code == f"{base_code}-1"
    assert response.json()["short_url"] == f"{TEST_BASE_URL}/{code}"
    details = client.get(f"/links/{code}")
    assert details.status_code == 200
    assert details.json() == {"code": code, "url": url}
    assert redis_db.get(f"link:{base_code}") == original_url
    repeated = client.post("/links", json={"url": url})
    assert repeated.status_code == 201
    assert repeated.json() == response.json()


def test_code_generation_exhausted(client: TestClient, redis_db: Redis) -> None:
    url = "https://example.org/exhausted"
    base_code = sha256(url.encode("utf-8")).hexdigest()[:6]
    original_url = "https://example.net/original"
    keys = [
        f"link:{base_code}" if attempt == 0 else f"link:{base_code}-{attempt}"
        for attempt in range(100)
    ]
    redis_db.mset(dict.fromkeys(keys, original_url))

    response = client.post("/links", json={"url": url})

    assert response.status_code == 503
    assert redis_db.mget(keys) == [original_url] * 100
    assert redis_db.get(f"link:{base_code}-100") is None
