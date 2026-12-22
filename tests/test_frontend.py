"""
tests/test_frontend.py  --  Phase 8: the Streamlit pages.

Each page is run headless with Streamlit's AppTest. The API client is wired to
the real FastAPI app and your test database (Gemini and Storage are fakes, as
in the other tests), so these tests exercise the whole path
page -> ApiClient -> FastAPI -> PostgreSQL.

Run:   pytest tests/test_frontend.py -v
"""

import uuid
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

import frontend.state as frontend_state
from frontend.api_client import ApiClient, ApiError
from frontend.components.forms import changed_fields, parse_specs
from frontend.components.ui import format_inr, stock_badge
from tests.conftest import make_payload
from tests.fakes import say, tool_call

ROOT = Path(__file__).resolve().parent.parent
PAGES = ROOT / "frontend" / "pages"
TIMEOUT = 30


# ------------------------------------------------------------------ fixtures
@pytest.fixture
def api(client, fakes, settings, monkeypatch):
    """An ApiClient talking to the in-process FastAPI app."""
    def factory():
        return ApiClient(http=client)
    monkeypatch.setattr(frontend_state, "make_client", factory)
    return factory


def open_page(name: str, guest: str | None = None) -> AppTest:
    at = AppTest.from_file(str(PAGES / name), default_timeout=TIMEOUT)
    if guest:
        at.query_params["g"] = guest
    return at.run()


def texts(at: AppTest) -> str:
    """All the visible text on the page, for simple 'is it there' checks."""
    parts = [e.value for e in at.markdown] + [e.value for e in at.caption] + [e.value for e in at.error]
    parts += [e.value for e in at.warning] + [e.value for e in at.info] + [e.value for e in at.success]
    return "\n".join(str(p) for p in parts)


def button(at: AppTest, key: str):
    return at.button(key=key)


def code(prefix="TST-"):
    return f"{prefix}{uuid.uuid4().hex[:8]}"


# ------------------------------------------------------------- pure helpers
class TestHelpers:
    @pytest.mark.parametrize("value,expected", [
        (2799, "₹2,799"), (899.5, "₹899.50"), (123456, "₹1,23,456"), (0.01, "₹0.01"), (10000000, "₹1,00,00,000"),
    ])
    def test_format_inr(self, value, expected):
        assert format_inr(value) == expected

    @pytest.mark.parametrize("qty,label,colour", [(0, "Out of stock", "red"), (3, "Only 3 left", "orange"),
                                                  (5, "Only 5 left", "orange"), (6, "In stock", "green")])
    def test_stock_badge(self, qty, label, colour):
        assert stock_badge(qty) == (label, colour)

    def test_parse_specs(self):
        assert parse_specs("") == {} and parse_specs('{"a": 1}') == {"a": 1}
        for bad in ("{oops", "[1, 2]", '"text"'):
            with pytest.raises(ValueError):
                parse_specs(bad)

    def test_changed_fields_sends_only_differences(self):
        original = {"price": 100.0, "stock_quantity": 5, "image_url": None, "brand": "A"}
        assert changed_fields(original, {"price": 100.004, "stock_quantity": 5, "image_url": "", "brand": "A"}) == {}
        assert changed_fields(original, {"price": 120.5, "stock_quantity": 4, "image_url": "https://x.io/a.png", "brand": "A"}) == {
            "price": 120.5, "stock_quantity": 4, "image_url": "https://x.io/a.png"}


class TestApiClient:
    def test_validation_errors_are_readable(self, api):
        with pytest.raises(ApiError) as caught:
            api().create_product({"product_code": "!", "sku": "x"})
        assert caught.value.status_code == 422
        assert "Product code has an invalid format" in caught.value.message and "Price is required" in caught.value.message
        assert "^" not in caught.value.message

    def test_unreachable_server(self):
        import httpx
        down = ApiClient(base_url="http://127.0.0.1:9", http=httpx.Client(base_url="http://127.0.0.1:9", timeout=2))
        with pytest.raises(ApiError) as caught:
            down.chat("hi", "g" * 20)
        assert "Cannot reach" in caught.value.message
        assert down.health() is False

# ------------------------------------------------------- shopping assistant
class TestShoppingAssistant:
    def test_empty_state_offers_starter_questions(self, api, guest_id):
        at = open_page("shopping_assistant.py", guest_id)
        assert not at.exception
        assert len(at.chat_message) == 0
        assert [b.label for b in at.button if b.key and b.key.startswith("starter_")]

    def test_question_shows_answer_product_card_and_live_price(self, api, fakes, guest_id, create_product):
        word = "zq" + uuid.uuid4().hex[:8]
        create_product(product_name=f"{word} Wireless Headphones", price=2799, stock_quantity=178)
        fakes.script(tool_call("search_products", query=word), say("Here is what I found."))
        at = open_page("shopping_assistant.py", guest_id)
        at.chat_input[0].set_value(f"Show me {word} headphones under 3000").run()
        assert not at.exception, at.exception
        assert [m.name for m in at.chat_message] == ["user", "assistant"]
        body = texts(at)
        assert "Here is what I found." in body and f"{word} Wireless Headphones" in body and "₹2,799" in body
        assert ":green-badge[In stock]" in body
        assert at.session_state["chat_session_id"]

    def test_starter_button_sends_the_question(self, api, fakes, guest_id):
        fakes.script(tool_call("get_policy", topic="returns"), say("Returns are accepted within 7 days."))
        at = open_page("shopping_assistant.py", guest_id)
        at.button(key="starter_1").click().run()
        assert not at.exception
        assert fakes.model.calls and at.chat_message[0].markdown[0].value == "What is your return policy?"
        assert any("7 days" in text for text in fakes.model.tool_results())

    def test_a_change_made_in_chat_is_confirmed_on_screen(self, api, fakes, guest_id, create_product, db):
        product = create_product(price=500, stock_quantity=9)
        fakes.script(tool_call("update_product", identifier=product["product_code"], price=450),
                     say("Done, the price is now ₹450."))
        at = open_page("shopping_assistant.py", guest_id)
        at.chat_input[0].set_value(f"yes, set {product['product_code']} to 450").run()
        assert not at.exception, at.exception
        assert f"Updated {product['product_code']} (price)" in texts(at)
        assert "₹450" in texts(at)
        row = db.execute("select price from products where product_code=%s", (product["product_code"],)).fetchone()
        assert float(row["price"]) == 450.0

    def test_follow_up_stays_in_the_same_conversation(self, api, fakes, guest_id):
        fakes.script(say("Hi!"), say("You are welcome."))
        at = open_page("shopping_assistant.py", guest_id)
        at.chat_input[0].set_value("hello").run()
        first = at.session_state["chat_session_id"]
        at.chat_input[0].set_value("thanks").run()
        assert at.session_state["chat_session_id"] == first
        assert len(at.chat_message) == 4

    def test_error_is_shown_and_not_stored_as_an_answer(self, api, fakes, guest_id):
        fakes.model.error = RuntimeError("503 service unavailable")
        at = open_page("shopping_assistant.py", guest_id)
        at.chat_input[0].set_value("show me cheap headphones").run()
        assert not at.exception
        assert any("temporarily unavailable" in e.value for e in at.error)
        fakes.model.error = None
        fakes.script(say("Here are some cheap headphones."))
        at.chat_input[0].set_value("show me cheap headphones").run()
        assert "Here are some cheap headphones." in texts(at)

    def test_earlier_conversations_can_be_reopened(self, api, fakes, guest_id):
        fakes.script(say("Hello! How can I help?"))
        at = open_page("shopping_assistant.py", guest_id)
        at.chat_input[0].set_value("hello there").run()
        first = at.session_state["chat_session_id"]
        # a new browser tab with the same guest id sees the old conversation in the sidebar
        again = open_page("shopping_assistant.py", guest_id)
        assert len(again.chat_message) == 0
        again.button(key=f"session_{first}").click().run()
        assert not again.exception
        assert [m.name for m in again.chat_message] == ["user", "assistant"]

    def test_new_conversation_button_clears_the_chat(self, api, fakes, guest_id):
        fakes.script(say("Hello!"))
        at = open_page("shopping_assistant.py", guest_id)
        at.chat_input[0].set_value("hello").run()
        next(b for b in at.sidebar.button if b.label == "New conversation").click().run()
        assert len(at.chat_message) == 0 and at.session_state["chat_session_id"] is None

    def test_a_guest_id_is_created_when_missing(self, api):
        at = AppTest.from_file(str(PAGES / "shopping_assistant.py"), default_timeout=TIMEOUT).run()
        assert len(at.query_params["g"]) == 32

    def test_the_other_guests_history_is_private(self, api, fakes, guest_id):
        fakes.script(say("Hello!"))
        at = open_page("shopping_assistant.py", guest_id)
        at.chat_input[0].set_value("hello").run()
        other = open_page("shopping_assistant.py", "testguest" + uuid.uuid4().hex[:20])
        assert [b for b in other.sidebar.button if b.key and b.key.startswith("session_")] == []


# ------------------------------------------------------------- no sign-in gate
def test_product_management_opens_without_sign_in(api):
    at = open_page("product_management.py")
    assert not at.exception and len(at.tabs) == 3


# ------------------------------------------------------ product management
class TestProductManagement:
    def test_lists_and_searches_products(self, api, create_product):
        word = "zq" + uuid.uuid4().hex[:8]
        create_product(product_name=f"{word} Desk Lamp")
        at = open_page("product_management.py")
        assert not at.exception
        at.text_input(key="pm_query").set_value(word).run()
        frame = at.dataframe[0].value
        assert list(frame["Name"]) == [f"{word} Desk Lamp"]

    def test_empty_search_guides_the_user(self, api):
        at = open_page("product_management.py")
        at.text_input(key="pm_query").set_value("zzznothingmatches999").run()
        assert any("No products match" in i.value for i in at.info)

    def test_edit_price_and_stock_reaches_the_chatbot(self, api, fakes, guest_id, create_product, db):
        word = "zq" + uuid.uuid4().hex[:8]
        product = create_product(product_name=f"{word} Speaker", price=1500, stock_quantity=20)
        at = open_page("product_management.py")
        at.text_input(key="pm_query").set_value(word).run()
        at.selectbox(key="pm_chosen").select(product["product_code"]).run()
        # The edit form comes first on the page, so its price and stock are the first two number inputs
        # (the Add tab has fields with the same labels further down).
        assert [n.label for n in at.number_input[:2]] == ["Price (₹)", "Stock quantity"]
        at.number_input[0].set_value(999.5)
        at.number_input[1].set_value(2)
        next(b for b in at.get("form_submit_button") if b.label == "Save changes").click().run()
        assert not at.exception, at.exception
        row = db.execute("select price, stock_quantity from products where product_code=%s", (product["product_code"],)).fetchone()
        assert float(row["price"]) == 999.5 and row["stock_quantity"] == 2

        fakes.script(tool_call("get_product", identifier=product["product_code"]), say("Here it is."))
        chat = open_page("shopping_assistant.py", guest_id)
        chat.chat_input[0].set_value(f"Show me {word} speaker").run()
        # the chatbot reads the live row, so it sees the staff edit at once
        assert any('"price_inr": 999.5' in t and '"stock_quantity": 2' in t for t in fakes.model.tool_results())
        assert "₹999.50" in texts(chat) and "Only 2 left" in texts(chat)

    def test_hiding_a_product_removes_it_from_the_store(self, api, client, create_product):
        word = "zq" + uuid.uuid4().hex[:8]
        product = create_product(product_name=f"{word} Kettle")
        at = open_page("product_management.py")
        at.text_input(key="pm_query").set_value(word).run()
        at.selectbox(key="pm_chosen").select(product["product_code"]).run()
        at.checkbox[-2].uncheck() if len(at.checkbox) > 2 else None
        visible = next(c for c in at.checkbox if c.label == "Visible to customers")
        visible.uncheck()
        next(b for b in at.get("form_submit_button") if b.label == "Save changes").click().run()
        assert client.get("/products", params={"q": word}).json()["total"] == 0
        at.toggle(key="pm_hidden").set_value(True).run()
        assert list(at.dataframe[0].value["Status"]) == ["Hidden"]

    def test_invalid_specs_json_is_reported_without_saving(self, api, create_product):
        word = "zq" + uuid.uuid4().hex[:8]
        product = create_product(product_name=f"{word} Fan")
        at = open_page("product_management.py")
        at.text_input(key="pm_query").set_value(word).run()
        at.selectbox(key="pm_chosen").select(product["product_code"]).run()
        next(t for t in at.text_area if t.label.startswith("Specifications")).set_value("{broken")
        next(b for b in at.get("form_submit_button") if b.label == "Save changes").click().run()
        assert any("not valid JSON" in e.value for e in at.error)

    def test_unchanged_form_does_not_call_the_api(self, api, create_product):
        word = "zq" + uuid.uuid4().hex[:8]
        product = create_product(product_name=f"{word} Iron")
        at = open_page("product_management.py")
        at.text_input(key="pm_query").set_value(word).run()
        at.selectbox(key="pm_chosen").select(product["product_code"]).run()
        next(b for b in at.get("form_submit_button") if b.label == "Save changes").click().run()
        assert any("Nothing was changed" in i.value for i in at.info)

    def test_permanent_delete_needs_confirmation(self, api, client, create_product):
        word = "zq" + uuid.uuid4().hex[:8]
        product = create_product(product_name=f"{word} Mixer")
        at = open_page("product_management.py")
        at.text_input(key="pm_query").set_value(word).run()
        at.selectbox(key="pm_chosen").select(product["product_code"]).run()
        delete = next(b for b in at.button if b.label == "Delete permanently")
        assert delete.disabled
        next(c for c in at.checkbox if c.label == "I understand this cannot be undone").check().run()
        next(b for b in at.button if b.label == "Delete permanently").click().run()
        assert client.get(f"/products/{product['id']}", params={"include_inactive": True}).status_code == 404

    def test_add_a_product(self, api, client):
        at = open_page("product_management.py")
        new_code = code()
        word = "zq" + uuid.uuid4().hex[:8]
        at.text_input(key="add_code_0").set_value(new_code)
        at.text_input(key="add_sku_0").set_value("TSTSKU-" + new_code[4:])
        at.text_input(key="add_name_0").set_value(f"{word} Lantern")
        at.text_input(key="add_brand_0").set_value("ZzTestBrand")
        at.text_area(key="add_description_0").set_value("A lantern created by the frontend tests.")
        at.number_input(key="add_price_0").set_value(349.0)
        at.number_input(key="add_stock_0").set_value(12)
        at.text_area(key="add_specs_0").set_value('{"color": "Green"}')
        next(b for b in at.get("form_submit_button") if b.label == "Add product").click().run()
        assert not at.exception, at.exception
        stored = client.get(f"/products/{new_code}").json()
        assert stored["price"] == 349.0 and stored["stock_quantity"] == 12 and stored["specifications"] == {"color": "Green"}
        assert at.session_state["pm_add_nonce"] == 1          # the form was emptied

    def test_add_product_errors_are_readable(self, api):
        at = open_page("product_management.py")
        next(b for b in at.get("form_submit_button") if b.label == "Add product").click().run()
        assert not at.exception
        message = " ".join(e.value for e in at.error)
        assert "Product code" in message and "Price" in message

    def test_duplicate_code_is_reported(self, api, create_product):
        existing = create_product()
        at = open_page("product_management.py")
        at.text_input(key="add_code_0").set_value(existing["product_code"])
        at.text_input(key="add_sku_0").set_value("TSTSKU-" + uuid.uuid4().hex[:8])
        at.text_input(key="add_name_0").set_value("Another thing")
        at.text_input(key="add_brand_0").set_value("ZzTestBrand")
        at.text_area(key="add_description_0").set_value("A duplicate product code test.")
        at.number_input(key="add_price_0").set_value(10.0)
        next(b for b in at.get("form_submit_button") if b.label == "Add product").click().run()
        assert at.error and "already" in at.error[0].value.lower()

    def test_csv_import_reports_added_and_skipped_rows(self, api, db):
        good = code()
        header = "product_id,sku,product_name,brand,category,description,price,stock_quantity,specifications,image_url,is_active\n"
        rows = (f'{good},TSTSKU-{good[4:]},CSV Test Item,ZzTestBrand,Electronics,"An item imported by the frontend test.",250,9,"{{}}",,True\n'
                f'{code()},BAD,x,,Electronics,short,-5,1,"{{}}",,True\n')
        at = open_page("product_management.py")
        at.get("file_uploader")[0].upload("test_products.csv", (header + rows).encode(), "text/csv").run()
        next(b for b in at.button if b.label == "Import products").click().run()
        assert not at.exception, at.exception
        assert any("Some rows were imported" in w.value for w in at.warning)
        metrics = {m.label: m.value for m in at.metric}
        assert metrics["Added"] == "1" and metrics["Skipped"] == "1"
        assert db.execute("select 1 from products where product_code=%s", (good,)).fetchone()

    def test_csv_with_no_valid_rows_says_nothing_was_imported(self, api):
        at = open_page("product_management.py")
        bad = "product_id,sku\nX,Y\n"
        at.get("file_uploader")[0].upload("test_bad.csv", bad.encode(), "text/csv").run()
        next(b for b in at.button if b.label == "Import products").click().run()
        assert not at.exception
        assert any("Nothing was imported" in e.value for e in at.error) or any("column" in e.value.lower() for e in at.error)


def test_app_entry_point_starts_on_the_shopping_assistant(api):
    at = AppTest.from_file(str(ROOT / "frontend" / "app.py"), default_timeout=TIMEOUT).run()
    assert not at.exception, at.exception
    assert any("Shopping assistant" in t.value for t in at.title)
