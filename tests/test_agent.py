"""
tests/test_agent.py  --  the LangChain chatbot: tools, CRUD through chat, safety.

The model is a scripted fake (tests/fakes.py); the agent, the tools and the
database are real. Each test says what the "model" does (which tool it calls)
and then checks what really happened in the database.
"""

import uuid

import pytest

from backend.agent.agent import ShopAgent
from backend.dependencies import get_agent
from backend.main import app
from tests.fakes import ScriptedModel
from backend.agent.policies import TOPICS, get_policy_text
from backend.agent.tools import TOOL_NAMES, ChatContext, build_tools
from tests.fakes import say, tool_call


def ask(client, guest_id, message, session_id=None):
    body = {"message": message, "guest_id": guest_id}
    if session_id:
        body["session_id"] = session_id
    return client.post("/chat", json=body)


def change_log(db, code):
    return db.execute("select * from product_changes where product_code=%s order by created_at", (code,)).fetchall()


# ----------------------------------------------------------------- policies.json
class TestPolicies:
    @pytest.mark.parametrize("topic, phrase", [
        ("returns", "7 days"), ("shipping", "Standard delivery"), ("warranty", "12 months"),
        ("payments", "Cash on Delivery"), ("contact", "support@shopmind.example"),
    ])
    def test_every_topic_is_readable(self, topic, phrase):
        assert phrase in get_policy_text(topic)

    def test_all_topics_exist_in_the_file(self):
        assert all(len(get_policy_text(t)) > 100 for t in TOPICS)

    def test_unknown_topic_lists_the_valid_ones(self):
        assert "returns" in get_policy_text("pizza")

    def test_the_agent_has_exactly_the_planned_tools(self):
        names = [t.name for t in build_tools(ChatContext("g" * 20))]
        assert names == TOOL_NAMES and len(names) == 12


# -------------------------------------------------------------------- read tools
class TestReading:
    def test_policy_question_uses_the_policy_tool(self, client, fakes, guest_id):
        fakes.script(tool_call("get_policy", topic="returns"), say("You have 7 days to return items."))
        reply = ask(client, guest_id, "What is your return policy?")
        assert reply.status_code == 200, reply.text
        assert "7 days" in reply.json()["answer"]
        assert any("The return window is 7 days" in text for text in fakes.model.tool_results())

    def test_search_returns_live_data_and_product_cards(self, client, fakes, guest_id, create_product):
        word = "zq" + uuid.uuid4().hex[:8]
        create_product(product_name=f"{word} Kettle", price=1234, stock_quantity=5)
        fakes.script(tool_call("search_products", query=word), say("Found it."))
        body = ask(client, guest_id, f"find {word}").json()
        assert [c["product_name"] for c in body["products"]] == [f"{word} Kettle"]
        assert body["products"][0]["price"] == 1234 and body["products"][0]["in_stock"] is True
        assert body["changes"] == []

    def test_search_sorted_by_price_finds_the_cheapest(self, client, fakes, guest_id, db):
        fakes.script(tool_call("search_products", sort_by="price", order="asc", limit=1), say("The cheapest is shown."))
        body = ask(client, guest_id, "which product is cheapest?").json()
        cheapest = db.execute("select min(price) as p from products where is_active").fetchone()["p"]
        assert float(body["products"][0]["price"]) == float(cheapest)

    def test_hidden_products_are_invisible_to_search_and_lookup(self, client, fakes, guest_id, create_product):
        product = create_product(is_active=False)
        fakes.script(tool_call("get_product", identifier=product["product_code"]), say("Sorry, not found."))
        ask(client, guest_id, f"tell me about {product['product_code']}")
        assert any("not found" in text.lower() for text in fakes.model.tool_results())

    def test_list_categories(self, client, fakes, guest_id):
        fakes.script(tool_call("list_categories"), say("We sell electronics and more."))
        ask(client, guest_id, "what do you sell?")
        assert any("Electronics" in text for text in fakes.model.tool_results())

    def test_prices_are_never_carried_in_history_the_model_must_look_again(self, client, fakes, guest_id, create_product):
        product = create_product(price=100)
        code = product["product_code"]
        fakes.script(tool_call("get_product", identifier=code), say("It costs ₹100."))
        first = ask(client, guest_id, f"price of {code}").json()
        client.put(f"/products/{code}", json={"price": 175})          # staff edit in between
        fakes.script(tool_call("get_product", identifier=code), say("Now ₹175."))
        ask(client, guest_id, "and now?", first["session_id"])
        assert any('"price_inr": 175.0' in text for text in fakes.model.tool_results())

    def test_follow_up_sends_the_earlier_messages_to_the_model(self, client, fakes, guest_id):
        fakes.script(say("Hello! How can I help?"), say("Glad to help."))
        first = ask(client, guest_id, "hello").json()
        ask(client, guest_id, "thanks", first["session_id"])
        sent = [m.text for m in fakes.model.last_messages]
        assert "hello" in sent and "Hello! How can I help?" in sent and "thanks" in sent


# ---------------------------------------------------------------- CRUD through chat
class TestChangingProducts:
    def test_update_price_and_stock(self, client, fakes, guest_id, create_product, db):
        product = create_product(price=500, stock_quantity=10)
        code = product["product_code"]
        fakes.script(tool_call("update_product", identifier=code, price=449.5, stock_quantity=3),
                     say("Done: ₹449.50 and 3 in stock."))
        body = ask(client, guest_id, "yes, go ahead").json()

        row = db.execute("select price, stock_quantity from products where product_code=%s", (code,)).fetchone()
        assert float(row["price"]) == 449.5 and row["stock_quantity"] == 3
        assert body["changes"] == [f"Updated {code} (price, stock_quantity)"]
        assert body["products"][0]["price"] == 449.5                       # the card shows the NEW price

        log = change_log(db, code)
        assert len(log) == 1 and log[0]["action"] == "update" and log[0]["guest_id"] == guest_id
        assert log[0]["before"] == {"price": 500.0, "stock_quantity": 10}
        assert log[0]["after"] == {"price": 449.5, "stock_quantity": 3}

    def test_invalid_price_is_rejected_and_nothing_changes(self, client, fakes, guest_id, create_product, db):
        product = create_product(price=500)
        code = product["product_code"]
        fakes.script(tool_call("update_product", identifier=code, price=-5), say("That price is not allowed."))
        body = ask(client, guest_id, "set price to -5").json()
        assert float(db.execute("select price from products where product_code=%s", (code,)).fetchone()["price"]) == 500
        assert any(text.startswith("ERROR") for text in fakes.model.tool_results())
        assert body["changes"] == [] and change_log(db, code) == []

    def test_update_with_nothing_to_change_is_refused(self, client, fakes, guest_id, create_product):
        code = create_product()["product_code"]
        fakes.script(tool_call("update_product", identifier=code), say("What should I change?"))
        ask(client, guest_id, "update it")
        assert any("no change was given" in text for text in fakes.model.tool_results())

    def test_updating_an_unknown_product_is_an_error(self, client, fakes, guest_id):
        fakes.script(tool_call("update_product", identifier="NOPE-999", price=10), say("I could not find it."))
        body = ask(client, guest_id, "change NOPE-999").json()
        assert any("not found" in text.lower() for text in fakes.model.tool_results())
        assert body["changes"] == []

    def test_unknown_category_is_an_error(self, client, fakes, guest_id, create_product, db):
        code = create_product()["product_code"]
        fakes.script(tool_call("update_product", identifier=code, category="Spaceships"), say("No such category."))
        ask(client, guest_id, "move it to Spaceships")
        assert any(text.startswith("ERROR") for text in fakes.model.tool_results())
        assert db.execute("select c.name from products p join categories c on c.id=p.category_id where product_code=%s",
                          (code,)).fetchone()["name"] == "Electronics"

    def test_add_a_product_gets_an_automatic_code_and_sku(self, client, fakes, guest_id, db):
        name = "Zq Chat Lamp " + uuid.uuid4().hex[:6]
        fakes.script(tool_call("create_product", product_name=name, brand="ZzBrand", category="Home & Kitchen",
                               description="A bright desk lamp added from the chat.", price=799, stock_quantity=12),
                     say("Added."))
        body = ask(client, guest_id, "yes, add it").json()
        row = db.execute("select * from products where product_name=%s", (name,)).fetchone()
        assert row and row["product_code"].startswith("PRD-") and row["sku"].startswith("CHT-")
        assert float(row["price"]) == 799 and row["stock_quantity"] == 12 and row["is_active"] is True
        assert body["changes"] == [f"Added {row['product_code']}"]
        log = change_log(db, row["product_code"])
        assert [entry["action"] for entry in log] == ["create"] and log[0]["after"]["product_name"] == name

    def test_two_products_added_in_a_row_get_different_codes(self, client, fakes, guest_id, db):
        names = ["Zq Twin A " + uuid.uuid4().hex[:6], "Zq Twin B " + uuid.uuid4().hex[:6]]
        for name in names:
            fakes.script(tool_call("create_product", product_name=name, brand="ZzBrand", category="Accessories",
                                   description="Added by the automated test.", price=10, stock_quantity=1), say("Added."))
            ask(client, guest_id, "add it")
        codes = [db.execute("select product_code from products where product_name=%s", (n,)).fetchone()["product_code"] for n in names]
        assert codes[0] != codes[1]

    def test_add_with_a_bad_value_creates_nothing(self, client, fakes, guest_id, db):
        name = "Zq Bad " + uuid.uuid4().hex[:6]
        fakes.script(tool_call("create_product", product_name=name, brand="B", category="Electronics",
                               description="short", price=10, stock_quantity=1), say("The description is too short."))
        ask(client, guest_id, "add it")
        assert db.execute("select 1 from products where product_name=%s", (name,)).fetchone() is None
        assert any(text.startswith("ERROR") for text in fakes.model.tool_results())

    def test_hide_a_product_then_restore_it(self, client, fakes, guest_id, create_product, db):
        code = create_product()["product_code"]
        fakes.script(tool_call("delete_product", identifier=code), say("Hidden."))
        body = ask(client, guest_id, "yes, hide it").json()
        assert body["changes"] == [f"Hid {code}"]
        assert db.execute("select is_active from products where product_code=%s", (code,)).fetchone()["is_active"] is False
        assert client.get(f"/products/{code}").status_code == 404                 # customers can no longer see it

        fakes.script(tool_call("update_product", identifier=code, is_active=True), say("It is back."))
        ask(client, guest_id, "yes, restore it")
        assert db.execute("select is_active from products where product_code=%s", (code,)).fetchone()["is_active"] is True
        assert [e["action"] for e in change_log(db, code)] == ["hide", "update"]

    def test_hiding_twice_is_reported(self, client, fakes, guest_id, create_product):
        code = create_product(is_active=False)["product_code"]
        fakes.script(tool_call("delete_product", identifier=code), say("It was already hidden."))
        ask(client, guest_id, "hide it")
        assert any("already hidden" in text for text in fakes.model.tool_results())

    def test_chat_can_never_erase_a_row(self, client, fakes, guest_id, create_product, db):
        code = create_product()["product_code"]
        fakes.script(tool_call("delete_product", identifier=code), say("Hidden."))
        ask(client, guest_id, "delete it permanently")
        assert db.execute("select 1 from products where product_code=%s", (code,)).fetchone() is not None

    def test_the_model_cannot_call_a_tool_that_does_not_exist(self, client, fakes, guest_id, db):
        fakes.script(tool_call("run_sql", query="delete from products"), say("I cannot do that."))
        assert ask(client, guest_id, "wipe everything").status_code == 200
        assert db.execute("select count(*) as n from products").fetchone()["n"] > 0

    def test_a_chat_change_shows_up_in_the_product_api_straight_away(self, client, fakes, guest_id, create_product):
        code = create_product(price=100)["product_code"]
        fakes.script(tool_call("update_product", identifier=code, price=222), say("Done."))
        ask(client, guest_id, "yes")
        assert client.get(f"/products/{code}").json()["price"] == 222


# ------------------------------------------------------------------- failure modes
class TestFailures:
    @pytest.mark.parametrize("error, status", [
        (RuntimeError("429 RESOURCE_EXHAUSTED quota"), 429),
        (RuntimeError("403 PERMISSION_DENIED api key invalid"), 503),
        (RuntimeError("500 internal error"), 503),
    ])
    def test_model_failures_become_clean_errors(self, client, fakes, guest_id, error, status):
        fakes.model.error = error
        reply = ask(client, guest_id, "hello")
        assert reply.status_code == status and "detail" in reply.json()

    def test_failed_turn_is_not_saved(self, client, fakes, guest_id):
        fakes.model.error = RuntimeError("500")
        ask(client, guest_id, "hello")
        assert client.get("/chat/history", params={"guest_id": guest_id}).json()["sessions"] == []

    def test_empty_answer_is_an_error(self, client, fakes, guest_id):
        fakes.script(say("   "))
        assert ask(client, guest_id, "hello").status_code == 502

    def test_an_endless_tool_loop_is_stopped(self, client, fakes, guest_id):
        fakes.script(*[tool_call("list_categories") for _ in range(40)])
        reply = ask(client, guest_id, "loop")
        assert reply.status_code == 502 and "too many steps" in reply.json()["detail"]

    def test_unknown_conversation_is_404(self, client, fakes, guest_id):
        assert ask(client, guest_id, "hi", str(uuid.uuid4())).status_code == 404

    def test_rate_limit_still_applies(self, client, fakes, guest_id, monkeypatch):
        from backend.config import get_settings
        monkeypatch.setattr(get_settings(), "chat_rate_limit_per_minute", 2)
        fakes.script(say("a"), say("b"))
        assert ask(client, guest_id, "1").status_code == 200
        assert ask(client, guest_id, "2").status_code == 200
        assert ask(client, guest_id, "3").status_code == 429


# --------------------------------------------------------------------------- history
class TestHistory:
    def test_history_lists_and_reads_conversations(self, client, fakes, guest_id):
        fakes.script(say("Hi there!"))
        first = ask(client, guest_id, "hello").json()
        listing = client.get("/chat/history", params={"guest_id": guest_id}).json()
        assert [s["id"] for s in listing["sessions"]] == [first["session_id"]]
        one = client.get("/chat/history", params={"guest_id": guest_id, "session_id": first["session_id"]}).json()
        assert [(m["role"], m["content"]) for m in one["messages"]] == [("user", "hello"), ("assistant", "Hi there!")]
        assert "sources" not in one["messages"][0]

    def test_another_guest_cannot_read_it(self, client, fakes, guest_id):
        fakes.script(say("Hi!"))
        first = ask(client, guest_id, "hello").json()
        other = "testguest" + uuid.uuid4().hex[:20]
        reply = client.get("/chat/history", params={"guest_id": other, "session_id": first["session_id"]})
        assert reply.status_code == 404

    def test_tools_used_are_recorded_with_the_answer(self, client, fakes, guest_id, db):
        fakes.script(tool_call("get_policy", topic="shipping"), say("Delivery takes 3 to 7 days."))
        first = ask(client, guest_id, "how long is delivery?").json()
        meta = db.execute("select metadata from chat_messages where session_id=%s and role='assistant'",
                          (first["session_id"],)).fetchone()["metadata"]
        assert meta["tools"] == ["get_policy"]


def test_a_busy_model_falls_back_to_the_next_one(client, guest_id):
    busy, spare = ScriptedModel(error=RuntimeError("503 UNAVAILABLE")), ScriptedModel(script=[say("From the spare.")])
    app.dependency_overrides[get_agent] = lambda: ShopAgent(model=busy, fallbacks=[spare])
    try:
        reply = client.post("/chat", json={"message": "hi", "guest_id": guest_id})
    finally:
        app.dependency_overrides.pop(get_agent, None)
    assert reply.status_code == 200 and reply.json()["answer"] == "From the spare."
    assert len(busy.calls) == 1
