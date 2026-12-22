"""
tests/test_imports.py  --  Phase 4: CSV import tests.

Run from the project root:   pytest tests/test_imports.py -v
"""

import csv
import io
import json
import uuid

import pytest

HEADER = ["product_id", "sku", "product_name", "brand", "category", "description",
          "price", "stock_quantity", "specifications", "image_url", "is_active"]


def make_row(**overrides) -> dict:
    unique = uuid.uuid4().hex[:8]
    row = {
        "product_id": f"TST-{unique}", "sku": f"TSTIMP-{unique}", "product_name": f"Import Test {unique}",
        "brand": "ZzImportBrand", "category": "Electronics",
        "description": "A product created by the import tests.", "price": "250.00", "stock_quantity": "15",
        "specifications": json.dumps({"color": "Blue", "size": "M"}),
        "image_url": "https://example.com/a.png", "is_active": "True",
    }
    row.update(overrides)
    return row


def make_csv(rows: list[dict], header: list[str] | None = None, bom: bool = False) -> bytes:
    header = header or HEADER
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=header, extrasaction="ignore")
    writer.writeheader()
    writer.writerows(rows)
    text = buffer.getvalue()
    return (("\ufeff" if bom else "") + text).encode("utf-8")


@pytest.fixture
def upload(client):
    def _upload(content: bytes, name: str = "test_import.csv"):
        return client.post("/imports/products", files={"file": (name, content, "text/csv")})
    return _upload


def fetch(client, code):
    return client.get(f"/products/{code}")


# ------------------------------------------------------------------ happy path
def test_valid_import_creates_products_and_audit_row(client, upload, db):
    rows = [make_row(price="199.99", stock_quantity="4"), make_row(), make_row(is_active="False")]
    response = upload(make_csv(rows))
    assert response.status_code == 200, response.text
    body = response.json()
    assert (body["status"], body["total_rows"], body["created"], body["updated"], body["failed"]) == \
           ("completed", 3, 3, 0, 0)
    assert body["errors"] == []

    first = fetch(client, rows[0]["product_id"]).json()
    assert first["price"] == 199.99 and first["stock_quantity"] == 4
    assert first["specifications"] == {"color": "Blue", "size": "M"}
    assert fetch(client, rows[2]["product_id"]).status_code == 404  # imported as inactive, so hidden

    audit = db.execute("select * from product_imports where id = %s", (body["import_id"],)).fetchone()
    assert audit["status"] == "completed" and audit["total_rows"] == 3 and audit["success_count"] == 3


def test_importing_the_same_file_again_updates_instead_of_duplicating(client, upload, db):
    rows = [make_row(price="100"), make_row(price="200")]
    assert upload(make_csv(rows)).json()["created"] == 2

    rows[0]["price"] = "111.11"
    rows[1]["stock_quantity"] = "99"
    second = upload(make_csv(rows)).json()
    assert (second["created"], second["updated"], second["status"]) == (0, 2, "completed")

    assert fetch(client, rows[0]["product_id"]).json()["price"] == 111.11
    assert fetch(client, rows[1]["product_id"]).json()["stock_quantity"] == 99
    codes = [r["product_id"] for r in rows]
    assert db.execute("select count(*) as n from products where product_code = any(%s)", (codes,)).fetchone()["n"] == 2


def test_utf8_bom_and_header_case_are_handled(client, upload):
    row = make_row()
    content = make_csv([row], header=[h.upper() for h in HEADER], bom=True)
    # DictWriter needs matching keys, so rebuild the rows with upper-case keys
    content = make_csv([{k.upper(): v for k, v in row.items()}], header=[h.upper() for h in HEADER], bom=True)
    assert upload(content).json()["created"] == 1
    assert fetch(client, row["product_id"]).status_code == 200


def test_optional_columns_may_be_missing(client, upload):
    required = HEADER[:8]
    row = make_row()
    response = upload(make_csv([row], header=required))
    assert response.status_code == 200
    product = fetch(client, row["product_id"]).json()
    assert product["specifications"] == {} and product["image_url"] is None and product["is_active"] is True


def test_unicode_text_survives(client, upload):
    row = make_row(product_name="Café Crème Maker ☕", description="Brews rich coffee, naïve cups, 日本語 OK.")
    assert upload(make_csv([row])).status_code == 200
    assert fetch(client, row["product_id"]).json()["product_name"] == "Café Crème Maker ☕"


# ----------------------------------------------------------------- bad rows
def test_partial_import_saves_valid_rows_and_reports_the_rest(client, upload):
    good = make_row()
    bad_price = make_row(price="abc")
    bad_category = make_row(category="Toys")
    bad_stock = make_row(stock_quantity="-4")
    bad_specs = make_row(specifications="{not json")
    bad_active = make_row(is_active="perhaps")
    body = upload(make_csv([good, bad_price, bad_category, bad_stock, bad_specs, bad_active])).json()

    assert body["status"] == "completed_with_errors"
    assert (body["total_rows"], body["created"], body["failed"]) == (6, 1, 5)
    assert fetch(client, good["product_id"]).status_code == 200
    for bad in (bad_price, bad_category, bad_stock, bad_specs, bad_active):
        assert fetch(client, bad["product_id"]).status_code == 404

    by_row = {e["row"]: e for e in body["errors"]}
    assert set(by_row) == {3, 4, 5, 6, 7}            # line 1 is the header, so the first data row is line 2
    assert by_row[3]["field"] == "price"
    assert by_row[4]["field"] == "category" and "Valid" in by_row[4]["message"]
    assert by_row[5]["field"] == "stock_quantity"
    assert by_row[6]["field"] == "specifications"
    assert by_row[7]["field"] == "is_active"
    assert all(e["product_code"] for e in body["errors"])


def test_error_field_uses_the_csv_column_name(client, upload):
    body = upload(make_csv([make_row(product_id="bad id!")])).json()
    assert body["errors"][0]["field"] == "product_id"


def test_all_rows_invalid_returns_422_and_saves_nothing(client, upload, db):
    rows = [make_row(price="0"), make_row(category="Nope")]
    response = upload(make_csv(rows))
    assert response.status_code == 422
    body = response.json()
    assert body["status"] == "failed" and body["created"] == 0 and body["failed"] == 2
    assert db.execute("select status from product_imports where id = %s", (body["import_id"],)).fetchone()["status"] == "failed"
    for row in rows:
        assert fetch(client, row["product_id"]).status_code == 404


def test_duplicates_inside_the_file_are_flagged(client, upload):
    first = make_row()
    same_code = make_row(product_id=first["product_id"])
    same_sku = make_row(sku=first["sku"])
    body = upload(make_csv([first, same_code, same_sku])).json()
    assert body["created"] == 1 and body["failed"] == 2
    messages = " ".join(e["message"] for e in body["errors"])
    assert "duplicate product_id" in messages and "duplicate sku" in messages
    assert "line 2" in messages  # points back to the first occurrence


def test_sku_owned_by_another_product_is_rejected(client, upload, create_product):
    owner = create_product()
    row = make_row(sku=owner["sku"])
    body = upload(make_csv([row, make_row()])).json()
    assert body["created"] == 1 and body["failed"] == 1
    assert body["errors"][0]["field"] == "sku" and owner["product_code"] in body["errors"][0]["message"]
    assert fetch(client, row["product_id"]).status_code == 404


def test_reimport_with_changed_sku_updates_the_product(client, upload):
    row = make_row()
    upload(make_csv([row]))
    row["sku"] = row["sku"] + "-v2"
    body = upload(make_csv([row])).json()
    assert body["updated"] == 1
    assert fetch(client, row["product_id"]).json()["sku"] == row["sku"]


# ---------------------------------------------------------------- bad files
def test_missing_required_column_is_422(client, upload):
    header = [h for h in HEADER if h != "price"]
    response = upload(make_csv([make_row()], header=header))
    assert response.status_code == 422
    assert "price" in response.json()["detail"]
    assert "required_columns" in response.json()


def test_wrong_extension_is_415(upload):
    assert upload(make_csv([make_row()]), name="products.xlsx").status_code == 415
    assert upload(b"anything", name="products").status_code == 415


@pytest.mark.parametrize("content,label", [
    (b"", "empty file"),
    (",".join(HEADER).encode() + b"\n", "header only"),
    (b"\xff\xfe\x00\x01 not utf8 \x80\x81", "binary garbage"),
])
def test_unusable_files_are_422(upload, content, label):
    assert upload(content).status_code == 422, label


def test_oversized_file_is_413(upload):
    assert upload(b"x" * (5 * 1024 * 1024 + 10)).status_code == 413


def test_too_many_rows_is_422(upload):
    header = ",".join(HEADER)
    content = (header + "\n" + "a,b,c,d,e,f,g,h,i,j,k\n" * 5001).encode()
    response = upload(content)
    assert response.status_code == 422 and "maximum" in response.json()["detail"]


def test_ragged_csv_does_not_crash(upload):
    content = (",".join(HEADER) + "\n" + "only,two\n").encode()
    assert upload(content).status_code in (422,)


def test_hostile_cell_content_is_stored_as_plain_text(client, upload, db):
    row = make_row(product_name="x'); DROP TABLE products; --", description="=cmd|' /C calc'!A0 and <script>alert(1)</script>")
    assert upload(make_csv([row])).status_code == 200
    stored = fetch(client, row["product_id"]).json()
    assert stored["product_name"] == "x'); DROP TABLE products; --"
    assert "<script>" in stored["description"]  # stored verbatim; escaping is the display layer's job
    assert db.execute("select count(*) as n from products").fetchone()["n"] > 0
