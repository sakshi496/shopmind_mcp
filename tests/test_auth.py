import httpx
import pytest

from backend.config import get_settings
from tests.fakes import say


@pytest.fixture
def login_on(monkeypatch):
    monkeypatch.setattr(get_settings(), "require_login", True)

    def fake(method, url, headers, **kwargs):
        user = headers["Authorization"].split()[1]
        return httpx.Response(200, json={"id": user})

    monkeypatch.setattr(httpx, "request", fake)


def test_chat_needs_login(client, login_on, guest_id):
    assert client.post("/chat", json={"message": "hi", "guest_id": guest_id}).status_code == 401
    assert client.get("/chat/history", params={"guest_id": guest_id}).status_code == 401


def test_history_follows_the_account(client, login_on, fakes, guest_id):
    me, other = {"Authorization": f"Bearer {guest_id}-me"}, {"Authorization": f"Bearer {guest_id}-you"}
    fakes.script(say("Hello"))
    assert client.post("/chat", json={"message": "hi", "guest_id": guest_id}, headers=me).status_code == 200
    mine = client.get("/chat/history", params={"guest_id": "z" * 20}, headers=me).json()["sessions"]
    theirs = client.get("/chat/history", params={"guest_id": guest_id}, headers=other).json()["sessions"]
    assert len(mine) == 1 and theirs == []
