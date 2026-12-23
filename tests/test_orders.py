import uuid

from backend.agent import tools


def test_order_confirm_privacy_and_reject_restores_stock(client, create_product, db, monkeypatch):
    monkeypatch.setattr(tools, "REQUIRE_CONFIRMATION", True)
    code = create_product(price=100, stock_quantity=5)["product_code"]
    me = "user_" + uuid.uuid4().hex
    ctx = tools.ChatContext(guest_id=me)
    by_name = {t.name: t for t in tools.build_tools(ctx)}
    by_name["place_order"].func(product_codes=[code], quantities=[2], name="A", phone="9999999999", address="Pune 411001")
    stock = lambda: client.get(f"/products/{code}").json()["stock_quantity"]
    assert stock() == 5

    tool_ctx = tools.ChatContext(guest_id=me, confirmed=True)
    confirmed = {t.name: t for t in tools.build_tools(tool_ctx)}
    args = db.execute("select args from pending_actions where owner = %s", (me,)).fetchone()["args"]
    assert "placed" in confirmed["place_order"].func(**args)
    assert stock() == 3
    other = {t.name: t for t in tools.build_tools(tools.ChatContext(guest_id="user_" + "0" * 32))}
    assert other["view_orders"].func() == "[]"
    order = db.execute("select id, total from orders where owner = %s", (me,)).fetchone()
    assert order["total"] == 289
    assert client.post(f"/orders/{order['id']}/reject").status_code == 200
    assert stock() == 5
    assert client.post(f"/orders/{order['id']}/approve").status_code == 409
    db.execute("delete from orders where owner = %s", (me,))
    db.execute("delete from pending_actions where owner = %s", (me,))


def test_delete_only_your_own_chat(client, db, guest_id):
    sid = db.execute("insert into chat_sessions (guest_id, title) values (%s, 't') returning id", (guest_id,)).fetchone()["id"]
    assert client.delete(f"/chat/history/{sid}", params={"guest_id": "testguest-someone-else"}).status_code == 404
    assert client.delete(f"/chat/history/{sid}", params={"guest_id": guest_id}).status_code == 200
