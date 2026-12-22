"""
tests/test_products.py  --  Phase 4: product API tests.

Run from the project root:   pytest tests/test_products.py -v
"""

import uuid

import pytest

from tests.conftest import make_payload


# --------------------------------------------------------------------------- health
def test_health_reports_database_ok(client):
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"
    assert response.json()["database"] == "ok"


# -------------------------------------------------------------------- open access
class TestNoKeyNeeded:
    def test_create_update_hide_and_erase_without_any_header(self, client):
        payload = make_payload()
        assert client.post("/products", json=payload).status_code == 201
        url = f"/products/{payload['product_code']}"
        assert client.put(url, json={"price": 1}).json()["price"] == 1
        assert client.delete(url).status_code == 200
        assert client.delete(url, params={"permanent": True}).status_code == 200
        assert client.get(url, params={"include_inactive": True}).status_code == 404


# ------------------------------------------------------------------------ create
class TestCreate:
    def test_create_and_fetch_by_id_and_code(self, client, create_product):
        product = create_product(price=2799.5, stock_quantity=7)
        assert product["category"] == "Electronics"
        assert product["price"] == 2799.5
        assert product["in_stock"] is True
        assert product["specifications"] == {"color": "Black", "weight": "1 kg"}

        by_id = client.get(f"/products/{product['id']}")
        by_code = client.get(f"/products/{product['product_code']}")
        assert by_id.status_code == by_code.status_code == 200
        assert by_id.json() == by_code.json() == product

    def test_category_is_case_insensitive(self, create_product):
        assert create_product(category="electronics")["category"] == "Electronics"
        assert create_product(category="HOME & KITCHEN")["category"] == "Home & Kitchen"

    def test_zero_stock_means_not_in_stock(self, create_product):
        assert create_product(stock_quantity=0)["in_stock"] is False

    def test_optional_fields_can_be_omitted(self, client):
        payload = make_payload()
        del payload["specifications"], payload["image_url"], payload["is_active"]
        response = client.post("/products", json=payload)
        assert response.status_code == 201
        body = response.json()
        assert body["specifications"] == {} and body["image_url"] is None and body["is_active"] is True

    def test_duplicate_sku_is_409(self, client, create_product):
        first = create_product()
        response = client.post("/products", json=make_payload(sku=first["sku"]))
        assert response.status_code == 409
        assert "SKU" in response.json()["detail"]

    def test_duplicate_product_code_is_409(self, client, create_product):
        first = create_product()
        response = client.post("/products", json=make_payload(product_code=first["product_code"]))
        assert response.status_code == 409
        assert "product_code" in response.json()["detail"]

    def test_unknown_category_is_422_and_lists_valid_ones(self, client):
        response = client.post("/products", json=make_payload(category="Toys"))
        assert response.status_code == 422
        assert "Valid categories" in response.json()["detail"]
        assert "Electronics" in response.json()["detail"]

    @pytest.mark.parametrize("field,value", [
        ("price", 0), ("price", -5), ("price", 12.345), ("price", "abc"), ("price", 99999999999),
        ("stock_quantity", -1), ("stock_quantity", 1.5), ("stock_quantity", "many"),
        ("product_name", ""), ("product_name", "x"), ("description", "short"),
        ("sku", "has space"), ("product_code", "bad/code"),
        ("image_url", "javascript:alert(1)"), ("image_url", "not a url"),
        ("specifications", {"nested": {"a": 1}}), ("specifications", {"list": [1, 2]}),
        ("specifications", ["not", "an", "object"]),
    ])
    def test_invalid_values_are_422(self, client, field, value):
        response = client.post("/products", json=make_payload(**{field: value}))
        assert response.status_code == 422, f"{field}={value!r} was accepted"

    def test_unknown_field_is_rejected(self, client):
        payload = make_payload()
        payload["prise"] = 5  # typo
        assert client.post("/products", json=payload).status_code == 422

    def test_missing_required_field_is_422(self, client):
        payload = make_payload()
        del payload["brand"]
        assert client.post("/products", json=payload).status_code == 422

    def test_whitespace_is_trimmed(self, create_product):
        assert create_product(product_name="   Padded Name   ")["product_name"] == "Padded Name"


# ------------------------------------------------------------------------ update
class TestUpdate:
    def test_price_and_stock_updates_are_live(self, client, create_product):
        product = create_product(price=100, stock_quantity=10)
        response = client.put(f"/products/{product['id']}", json={"price": 89.99, "stock_quantity": 0})
        assert response.status_code == 200
        fresh = client.get(f"/products/{product['id']}").json()
        assert fresh["price"] == 89.99
        assert fresh["stock_quantity"] == 0 and fresh["in_stock"] is False
        assert fresh["updated_at"] > product["updated_at"]

    def test_partial_update_leaves_other_fields_alone(self, client, create_product):
        product = create_product()
        response = client.put(f"/products/{product['product_code']}", json={"brand": "ZzOtherBrand"})
        body = response.json()
        assert body["brand"] == "ZzOtherBrand"
        assert body["product_name"] == product["product_name"]
        assert body["price"] == product["price"]
        assert body["specifications"] == product["specifications"]

    def test_change_category_and_specifications(self, client, create_product):
        product = create_product()
        body = client.put(f"/products/{product['id']}",
                          json={"category": "clothing", "specifications": {"size": "L"}}).json()
        assert body["category"] == "Clothing"
        assert body["specifications"] == {"size": "L"}

    def test_clear_image_url(self, client, create_product):
        product = create_product()
        body = client.put(f"/products/{product['id']}", json={"image_url": None}).json()
        assert body["image_url"] is None

    def test_empty_body_is_422(self, client, create_product):
        product = create_product()
        assert client.put(f"/products/{product['id']}", json={}).status_code == 422

    def test_product_code_cannot_be_changed(self, client, create_product):
        product = create_product()
        response = client.put(f"/products/{product['id']}", json={"product_code": "TST-changed"})
        assert response.status_code == 422

    @pytest.mark.parametrize("body", [{"price": None}, {"price": 0}, {"stock_quantity": -3}, {"category": "Toys"}])
    def test_invalid_updates_are_rejected(self, client, create_product, body):
        product = create_product()
        assert client.put(f"/products/{product['id']}", json=body).status_code == 422
        assert client.get(f"/products/{product['id']}").json()["price"] == 100.0

    def test_sku_conflict_is_409(self, client, create_product):
        a, b = create_product(), create_product()
        response = client.put(f"/products/{b['id']}", json={"sku": a["sku"]})
        assert response.status_code == 409

    def test_update_unknown_product_is_404(self, client):
        assert client.put(f"/products/{uuid.uuid4()}", json={"price": 5}).status_code == 404
        assert client.put("/products/TST-does-not-exist", json={"price": 5}).status_code == 404


# ------------------------------------------------------------------------ delete
class TestDelete:
    def test_soft_delete_hides_product_from_the_public(self, client, create_product):
        product = create_product()
        response = client.delete(f"/products/{product['id']}")
        assert response.status_code == 200
        assert response.json()["permanent"] is False

        assert client.get(f"/products/{product['id']}").status_code == 404
        listed = client.get("/products", params={"brand": "ZzTestBrand", "page_size": 100}).json()["items"]
        assert product["id"] not in [p["id"] for p in listed]

    def test_hidden_products_can_be_requested(self, client, create_product):
        product = create_product()
        client.delete(f"/products/{product['id']}")

        assert client.get(f"/products/{product['id']}", params={"include_inactive": True}).json()["is_active"] is False
        listed = client.get("/products", params={"include_inactive": True, "brand": "ZzTestBrand", "page_size": 100}).json()["items"]
        assert product["id"] in [p["id"] for p in listed]

    def test_soft_deleted_product_can_be_reactivated(self, client, create_product):
        product = create_product()
        client.delete(f"/products/{product['id']}")
        client.put(f"/products/{product['id']}", json={"is_active": True})
        assert client.get(f"/products/{product['id']}").status_code == 200

    def test_permanent_delete_removes_the_row(self, client, create_product, db):
        product = create_product()
        response = client.delete(f"/products/{product['id']}", params={"permanent": True})
        assert response.json()["permanent"] is True
        assert client.get(f"/products/{product['id']}").status_code == 404
        assert db.execute("select count(*) as n from products where id = %s", (product["id"],)).fetchone()["n"] == 0

    def test_delete_unknown_product_is_404(self, client):
        assert client.delete(f"/products/{uuid.uuid4()}").status_code == 404
        assert client.delete("/products/TST-nope").status_code == 404


# ------------------------------------------------------------ search and filters
@pytest.fixture
def catalogue(create_product):
    """Five known products under a unique brand, so the filters can be checked exactly."""
    brand = f"ZzBrand{uuid.uuid4().hex[:6]}"
    items = [
        create_product(brand=brand, product_name="Alpha Wireless Headphones", price=1000, stock_quantity=5,
                       category="Electronics", description="Comfortable over-ear headphones with deep bass."),
        create_product(brand=brand, product_name="Beta Bluetooth Speaker", price=2500, stock_quantity=0,
                       category="Electronics", description="Portable speaker with long battery life."),
        create_product(brand=brand, product_name="Gamma Running Shoes", price=3000, stock_quantity=12,
                       category="Sports & Fitness", description="Lightweight shoes for daily running."),
        create_product(brand=brand, product_name="Delta Cotton Shirt", price=500, stock_quantity=40,
                       category="Clothing", description="Soft cotton shirt for everyday wear."),
        create_product(brand=brand, product_name="Epsilon Yoga Mat", price=1500, stock_quantity=3,
                       category="Sports & Fitness", description="Non-slip yoga mat for home workouts."),
    ]
    return brand, items


def names(response) -> list[str]:
    assert response.status_code == 200, response.text
    return [p["product_name"] for p in response.json()["items"]]


class TestSearchAndFilters:
    def test_filter_by_brand_is_case_insensitive(self, client, catalogue):
        brand, _ = catalogue
        assert len(names(client.get("/products", params={"brand": brand.lower()}))) == 5

    def test_filter_by_category(self, client, catalogue):
        brand, _ = catalogue
        result = names(client.get("/products", params={"brand": brand, "category": "sports & fitness"}))
        assert sorted(result) == ["Epsilon Yoga Mat", "Gamma Running Shoes"]

    def test_price_range_is_inclusive(self, client, catalogue):
        brand, _ = catalogue
        result = names(client.get("/products", params={"brand": brand, "min_price": 1000, "max_price": 2500}))
        assert sorted(result) == ["Alpha Wireless Headphones", "Beta Bluetooth Speaker", "Epsilon Yoga Mat"]

    def test_under_a_budget(self, client, catalogue):
        brand, _ = catalogue
        assert sorted(names(client.get("/products", params={"brand": brand, "max_price": 1000}))) == [
            "Alpha Wireless Headphones", "Delta Cotton Shirt"]

    def test_in_stock_filter(self, client, catalogue):
        brand, _ = catalogue
        in_stock = names(client.get("/products", params={"brand": brand, "in_stock": True}))
        out_of_stock = names(client.get("/products", params={"brand": brand, "in_stock": False}))
        assert "Beta Bluetooth Speaker" not in in_stock and len(in_stock) == 4
        assert out_of_stock == ["Beta Bluetooth Speaker"]

    def test_filters_combine(self, client, catalogue):
        brand, _ = catalogue
        result = names(client.get("/products", params={
            "brand": brand, "category": "Sports & Fitness", "max_price": 2000, "in_stock": True}))
        assert result == ["Epsilon Yoga Mat"]

    def test_search_matches_word_forms(self, client, catalogue):
        brand, _ = catalogue
        # "headphone" (singular) must find "Headphones": that is what full-text search adds over plain LIKE.
        assert names(client.get("/products", params={"brand": brand, "q": "headphone"})) == ["Alpha Wireless Headphones"]

    def test_search_matches_partial_words_and_descriptions(self, client, catalogue):
        brand, _ = catalogue
        assert names(client.get("/products", params={"brand": brand, "q": "Blueto"})) == ["Beta Bluetooth Speaker"]
        assert names(client.get("/products", params={"brand": brand, "q": "workouts"})) == ["Epsilon Yoga Mat"]

    def test_search_finds_by_product_code_and_sku(self, client, catalogue):
        _, items = catalogue
        assert [p["id"] for p in client.get("/products", params={"q": items[0]["sku"]}).json()["items"]] == [items[0]["id"]]
        assert [p["id"] for p in client.get("/products", params={"q": items[1]["product_code"]}).json()["items"]] == [items[1]["id"]]

    def test_like_wildcards_are_treated_literally(self, client, catalogue):
        assert client.get("/products", params={"q": "%"}).json()["total"] == 0
        assert client.get("/products", params={"q": "_"}).json()["total"] == 0

    @pytest.mark.parametrize("text", [
        "'; drop table products; --", "' OR '1'='1", "\"; select pg_sleep(5); --", "\\", "ünïcödé 日本語", "a" * 90,
    ])
    def test_hostile_search_text_is_just_text(self, client, db, text):
        before = db.execute("select count(*) as n from products").fetchone()["n"]
        for param in ("q", "brand", "category"):
            assert client.get("/products", params={param: text}).status_code == 200
        assert db.execute("select count(*) as n from products").fetchone()["n"] == before

    def test_sorting(self, client, catalogue):
        brand, _ = catalogue
        base = {"brand": brand}
        assert names(client.get("/products", params={**base, "sort_by": "price"})) == [
            "Delta Cotton Shirt", "Alpha Wireless Headphones", "Epsilon Yoga Mat", "Beta Bluetooth Speaker", "Gamma Running Shoes"]
        assert names(client.get("/products", params={**base, "sort_by": "price", "order": "desc"}))[0] == "Gamma Running Shoes"
        assert names(client.get("/products", params={**base, "sort_by": "stock"}))[0] == "Beta Bluetooth Speaker"
        assert names(client.get("/products", params={**base}))[0] == "Alpha Wireless Headphones"  # default: by name

    def test_pagination(self, client, catalogue):
        brand, _ = catalogue
        params = {"brand": brand, "sort_by": "name", "page_size": 2}
        page1 = client.get("/products", params={**params, "page": 1}).json()
        page3 = client.get("/products", params={**params, "page": 3}).json()
        page4 = client.get("/products", params={**params, "page": 4}).json()
        assert (page1["total"], page1["pages"], len(page1["items"])) == (5, 3, 2)
        assert len(page3["items"]) == 1
        assert page4["items"] == [] and page4["total"] == 5

    @pytest.mark.parametrize("params", [
        {"min_price": 10, "max_price": 5}, {"sort_by": "color"}, {"sort_by": "relevance"}, {"order": "sideways"},
        {"page": 0}, {"page_size": 0}, {"page_size": 1000}, {"min_price": -1}, {"in_stock": "maybe"},
        {"colour": "red"},  # unknown parameter, probably a typo
    ])
    def test_bad_query_parameters_are_422(self, client, params):
        assert client.get("/products", params=params).status_code == 422

    def test_unknown_product_is_404(self, client):
        assert client.get(f"/products/{uuid.uuid4()}").status_code == 404
        assert client.get("/products/PRD-DOES-NOT-EXIST").status_code == 404
        assert client.get("/products/'; drop table products; --").status_code == 404
