from backend.api.auth import is_admin
from backend.main import app


def test_admin_switches_provider(client):
    url = "https://demo.trycloudflare.com"
    assert client.put("/llm-settings", json={"provider": "selfhosted", "base_url": url}).status_code == 200
    assert client.get("/llm-settings").json() == {"provider": "selfhosted", "base_url": url}
    bad = {"provider": "selfhosted", "base_url": "http://example.com"}
    assert client.put("/llm-settings", json=bad).status_code == 422
    assert client.put("/llm-settings", json={"provider": "gemini"}).status_code == 200


def test_customer_cannot_see_settings(client, monkeypatch):
    monkeypatch.setitem(app.dependency_overrides, is_admin, lambda: False)
    assert client.get("/llm-settings").status_code == 403
