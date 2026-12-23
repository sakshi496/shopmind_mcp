from backend.agent import tools


def test_nothing_changes_until_the_owner_confirms(client, create_product, db, monkeypatch, guest_id):
    monkeypatch.setattr(tools, "REQUIRE_CONFIRMATION", True)
    code = create_product(price=100)["product_code"]
    ctx = tools.ChatContext(guest_id=guest_id, is_admin=True)
    update = next(t for t in tools.build_tools(ctx) if t.name == "update_product")
    assert "NOT DONE" in update.func(identifier=code, price=150)
    assert client.get(f"/products/{code}").json()["price"] == 100

    url = f"/approvals/{ctx.proposals[0]}/confirm"
    assert client.post(url, params={"guest_id": "testguest-someone-else"}).status_code == 404
    assert client.post(url, params={"guest_id": guest_id}).status_code == 200
    assert client.get(f"/products/{code}").json()["price"] == 150
    assert client.post(url, params={"guest_id": guest_id}).status_code == 404     # only once
    db.execute("delete from public.pending_actions where owner = %s", (guest_id,))
