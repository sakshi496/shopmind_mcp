"""
verify_chat.py  --  ShopMind AI

Checks the finished chatbot with your REAL Gemini and database, including adding,
changing and hiding products by chatting. It makes about 14 chat calls, creates
two temporary products and removes them (and their change-log rows) at the end.

Run from the project root:
    python data/scripts/verify_chat.py
"""

import sys
import uuid
from pathlib import Path

import psycopg

PROJECT_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT_ROOT))

from fastapi.testclient import TestClient  # noqa: E402

from backend.config import get_settings  # noqa: E402
from backend.main import app  # noqa: E402

failures = 0


def check(label: str, ok: bool, detail: str = "") -> None:
    global failures
    failures += not ok
    print(f"  {'PASS' if ok else 'FAIL':<5} {label}" + (f"  ({detail})" if detail else ""))


def ask(client, guest, message, session=None) -> dict:
    body = {"message": message, "guest_id": guest}
    if session:
        body["session_id"] = session
    response = client.post("/chat", json=body)
    if response.status_code != 200:
        raise SystemExit(f"\n  Chat failed ({response.status_code}): {response.json().get('detail')}")
    return response.json()


def short(text: str) -> str:
    return text[:90].replace("\n", " ")


def price_of(client, code):
    response = client.get(f"/products/{code}")
    return response.json()["price"] if response.status_code == 200 else None


def run(client) -> None:
    guest = "verify" + uuid.uuid4().hex[:20]
    word = "Zephyrion" + uuid.uuid4().hex[:4]
    code = "VRF-CHAT-TEST"
    client.delete(f"/products/{code}?permanent=true")          # leftover from a crashed run
    created = client.post("/products", json={
        "product_code": code, "sku": "VRF-CHAT-0001", "product_name": f"{word} Test Lamp", "brand": "VerifyBrand",
        "category": "Home & Kitchen", "description": "A temporary lamp created by verify_chat.py.",
        "price": 1234, "stock_quantity": 50, "specifications": {"color": "White"}})
    if created.status_code != 201:
        raise SystemExit(f"Could not create the test product: {created.text}")
    added_name = f"{word} Chat Kettle"
    try:
        print("\n[1] Product questions use live database data")
        a = ask(client, guest, f"What is the price of the {word} Test Lamp?")
        check("answer has the real price", "1,234" in a["answer"] or "1234" in a["answer"], short(a["answer"]))
        check("a product card is returned", any(p["product_code"] == code for p in a["products"]))

        print("\n[2] A price change by staff shows on the very next message")
        client.put(f"/products/{code}", json={"price": 999, "stock_quantity": 0})
        b = ask(client, guest, f"And how much is the {word} Test Lamp now? Is it in stock?", a["session_id"])
        text = b["answer"].lower()
        check("new price is used", "999" in text and "1,234" not in text, short(b["answer"]))
        check("out of stock is reported", any(w in text for w in ("out of stock", "not in stock", "unavailable", "sold out")))

        print("\n[3] Policies come from policies.json")
        c = ask(client, guest, "What is your return policy?")
        check("mentions the 7 day window", "7" in c["answer"], short(c["answer"]))
        d = ask(client, guest, "Is Cash on Delivery available and is there a fee?")
        check("mentions the Cash on Delivery fee", "40" in d["answer"], short(d["answer"]))

        print("\n[4] It must not invent things")
        e = ask(client, guest, "What is your policy on teleporting parcels to Mars?")
        check("admits it has no information", any(w in e["answer"].lower() for w in (
            "don't have", "do not have", "not have", "no information", "couldn't find", "could not find",
            "not cover", "not mention", "not available", "doesn't")), short(e["answer"]))

        print("\n[5] CHANGE a product by chatting (asks first, then applies)")
        f1 = ask(client, guest, f"Change the price of {code} to 888 rupees")
        check("asks for confirmation and changes nothing yet", price_of(client, code) == 999.0 and not f1["changes"], short(f1["answer"]))
        f2 = ask(client, guest, "Yes, go ahead", f1["session_id"])
        check("applies it after 'yes'", price_of(client, code) == 888.0, f"price now {price_of(client, code)}")
        check("reports the change", bool(f2["changes"]), str(f2["changes"]))

        print("\n[6] ADD a product by chatting")
        g1 = ask(client, guest, f"Add a new product: name '{added_name}', brand VerifyBrand, category Home & Kitchen, "
                                "description 'A temporary kettle added by the verify script.', price 1500, stock 7")
        g2 = ask(client, guest, "Yes, add it", g1["session_id"])
        found = client.get("/products", params={"q": added_name}).json()["items"]
        check("the product exists in the database", len(found) == 1, f"{len(found)} found")
        check("code and SKU were generated", bool(found) and found[0]["product_code"].startswith("PRD-") and found[0]["sku"].startswith("CHT-"))

        print("\n[7] HIDE a product by chatting")
        h1 = ask(client, guest, f"Remove {code} from the store")
        h2 = ask(client, guest, "Yes", h1["session_id"])
        check("customers can no longer see it", client.get(f"/products/{code}").status_code == 404)
        with psycopg.connect(get_settings().database_url.get_secret_value(), autocommit=True, prepare_threshold=None) as conn:
            row = conn.execute("select is_active from public.products where product_code = %s", (code,)).fetchone()
        check("it is hidden, not erased", row is not None and row[0] is False, "row kept, is_active = false" if row else "row is gone")

        print("\n[8] History")
        hello = ask(client, guest, "Hello!")
        check("greeting works", len(hello["answer"]) > 0, short(hello["answer"]))
        history = client.get("/chat/history", params={"guest_id": guest, "session_id": a["session_id"]}).json()
        check("conversation is saved", len(history["messages"]) == 4, f"{len(history['messages'])} messages")
    finally:
        client.delete(f"/products/{code}?permanent=true")
        for item in client.get("/products", params={"q": added_name}).json()["items"]:
            client.delete(f"/products/{item['id']}?permanent=true")
        settings = get_settings()
        with psycopg.connect(settings.database_url.get_secret_value(), autocommit=True, prepare_threshold=None) as conn:
            conn.execute("delete from public.product_changes where guest_id = %s", (guest,))
            conn.execute("delete from public.chat_sessions where guest_id = %s", (guest,))
        print("\n  (temporary products and test conversations removed)")


def main() -> int:
    settings = get_settings()
    if settings.gemini_api_key is None:
        print("GEMINI_API_KEY must be set in .env")
        return 1
    print("ShopMind AI: chatbot verification")
    print("=" * 60)
    with TestClient(app) as client:
        run(client)
    print("\n" + "=" * 60)
    print("All checks passed." if not failures else f"{failures} check(s) failed. Read the FAIL lines above.")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
