"""HTTP-тести CRUD з незалежною SQLite-базою для кожного сценарію."""

from collections.abc import Iterator
from pathlib import Path

from fastapi.testclient import TestClient
import httpx
import pytest

from ..app.main import create_app

USER = {"name": "Olena", "email": "olena@example.com"}
SECOND = {"name": "Ivan", "email": "ivan@example.com"}


@pytest.fixture
def client(tmp_path: Path) -> Iterator[TestClient]:
    with TestClient(create_app(tmp_path / "test_users.sqlite3")) as test_client:
        yield test_client


@pytest.fixture
def user_id(client: TestClient) -> int:
    response = client.post("/users", json=USER)
    assert response.status_code == 201
    return int(response.json()["id"])


def test_create_user_returns_json(client: TestClient) -> None:
    response: httpx.Response = client.post("/users", json=USER)
    assert response.status_code == 201
    assert response.headers["content-type"] == "application/json"
    assert response.json() == {"id": 1, **USER}


def test_empty_list(client: TestClient) -> None:
    response = client.get("/users")
    assert response.status_code == 200
    assert response.json() == []


def test_read_user(client: TestClient, user_id: int) -> None:
    response = client.get(f"/users/{user_id}")
    assert response.status_code == 200
    assert response.json() == {"id": user_id, **USER}


def test_list_multiple_users(client: TestClient, user_id: int) -> None:
    second = client.post("/users", json=SECOND).json()
    response = client.get("/users")
    assert response.status_code == 200
    assert response.json() == [{"id": user_id, **USER}, second]
    assert second == {"id": user_id + 1, **SECOND}


@pytest.mark.parametrize(
    "payload",
    [
        {},
        {"name": "Olena"},
        {"email": "olena@example.com"},
        {"name": "", "email": "olena@example.com"},
        {"name": "   ", "email": "olena@example.com"},
        {"name": "x" * 81, "email": "olena@example.com"},
        {"name": 123, "email": "olena@example.com"},
        {"name": "Olena", "email": "bad-email"},
        {"name": "Olena", "email": None},
        {**USER, "admin": True},
        [USER],
    ],
)
def test_invalid_create_payload(
    client: TestClient, payload: dict[str, object] | list[dict[str, str]]
) -> None:
    response = client.post("/users", json=payload)
    assert response.status_code == 422
    assert isinstance(response.json()["detail"], list)
    assert client.get("/users").json() == []


@pytest.mark.parametrize("method", ["GET", "PUT", "DELETE"])
def test_missing_user(client: TestClient, method: str) -> None:
    kwargs = {"json": USER} if method == "PUT" else {}
    response = client.request(method, "/users/999", **kwargs)
    assert response.status_code == 404
    assert response.json() == {"detail": "User not found"}


@pytest.mark.parametrize("invalid_id", ["abc", "-1", "0", str(2**63)])
def test_invalid_path_parameter(client: TestClient, invalid_id: str) -> None:
    response = client.get(f"/users/{invalid_id}")
    assert response.status_code == 422
    assert response.json()["detail"][0]["loc"] == ["path", "id"]


@pytest.mark.parametrize("email", ["olena@example.com", "OLENA@EXAMPLE.COM"])
def test_duplicate_email(client: TestClient, user_id: int, email: str) -> None:
    response = client.post("/users", json={"name": "Duplicate", "email": email})
    assert response.status_code == 409
    assert response.json() == {"detail": "Email already registered"}
    assert client.get("/users").json() == [{"id": user_id, **USER}]


def test_normalizes_name_and_email(client: TestClient) -> None:
    response = client.post("/users", json={"name": "  Olena ", "email": "OLENA@EXAMPLE.COM"})
    assert response.status_code == 201
    assert response.json() == {"id": 1, **USER}


def test_update_and_read_back(client: TestClient, user_id: int) -> None:
    response = client.put(f"/users/{user_id}", json=SECOND)
    assert response.status_code == 200
    assert response.json() == {"id": user_id, **SECOND}
    assert client.get(f"/users/{user_id}").json() == response.json()


def test_update_can_keep_own_email(client: TestClient, user_id: int) -> None:
    response = client.put(f"/users/{user_id}", json={**USER, "name": "New name"})
    assert response.status_code == 200
    assert response.json()["email"] == USER["email"]


def test_update_conflict_does_not_change_user(client: TestClient, user_id: int) -> None:
    client.post("/users", json=SECOND)
    response = client.put(f"/users/{user_id}", json=SECOND)
    assert response.status_code == 409
    assert client.get(f"/users/{user_id}").json() == {"id": user_id, **USER}


def test_invalid_update_leaves_user_unchanged(client: TestClient, user_id: int) -> None:
    response = client.put(f"/users/{user_id}", json={"name": "Only name"})
    assert response.status_code == 422
    assert client.get(f"/users/{user_id}").json() == {"id": user_id, **USER}


def test_delete_and_read_back(client: TestClient, user_id: int) -> None:
    response = client.delete(f"/users/{user_id}")
    assert response.status_code == 204
    assert response.content == b""
    assert client.get(f"/users/{user_id}").status_code == 404
    assert client.delete(f"/users/{user_id}").status_code == 404
    assert client.get("/users").json() == []


def test_malformed_json(client: TestClient) -> None:
    response = client.post("/users", content=b"{", headers={"Content-Type": "application/json"})
    assert response.status_code == 422
    assert response.json()["detail"][0]["type"] == "json_invalid"


def test_invalid_method(client: TestClient, user_id: int) -> None:
    assert client.patch(f"/users/{user_id}", json=SECOND).status_code == 405


def test_data_is_isolated_across_databases(tmp_path: Path) -> None:
    with TestClient(create_app(tmp_path / "first.db")) as first:
        with TestClient(create_app(tmp_path / "second.db")) as second:
            assert first.post("/users", json=USER).status_code == 201
            assert second.get("/users").json() == []
            assert second.post("/users", json=USER).status_code == 201


def test_data_survives_app_restart(tmp_path: Path) -> None:
    database = tmp_path / "persistent.db"
    with TestClient(create_app(database)) as first:
        response = first.post("/users", json=USER)
        assert response.status_code == 201
    with TestClient(create_app(database)) as second:
        assert second.get("/users").json() == [response.json()]
