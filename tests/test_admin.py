from backend.agent.tools import ChatContext, build_tools
from backend.api.auth import is_admin
from backend.main import app


def test_customer_cannot_change_products(client, monkeypatch):
    monkeypatch.setitem(app.dependency_overrides, is_admin, lambda: False)
    assert client.post("/products", json={}).status_code in (403, 422)
    assert client.delete("/products/PRD-001").status_code == 403
    assert client.post("/imports/products", files={"file": ("a.csv", b"x")}).status_code == 403
    assert client.get("/products", params={"include_inactive": True}).status_code == 403
    assert client.get("/products").status_code == 200


def test_write_tool_refuses_customer():
    tool = next(t for t in build_tools(ChatContext(guest_id="testguest")) if t.name == "delete_product")
    assert "only an admin" in tool.func(identifier="PRD-001")
