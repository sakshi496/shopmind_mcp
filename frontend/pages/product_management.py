"""
frontend/pages/product_management.py  --  ShopMind AI (Phase 8)

Browse, add, edit and hide/delete products, and import a CSV.
Changes go straight to the database, so the chatbot quotes the new price and
stock on its very next answer.
"""

import hashlib

import pandas as pd
import streamlit as st

from frontend import config
from frontend.api_client import ApiError
from frontend.components.forms import SAMPLE_CSV, category_options, changed_fields, parse_specs, specs_to_text
from frontend.components.ui import format_inr, show_error
from frontend.state import get_client

st.title("Product management")
client = get_client()

if message := st.session_state.pop("flash", None):
    st.toast(message)

products_tab, add_tab, import_tab = st.tabs(["Products", "Add a product", "Import from CSV"])


def flash(message: str) -> None:
    st.session_state["flash"] = message


# ======================================================================== products
def products_panel():
    f1, f2, f3, f4 = st.columns([3, 2, 2, 2], vertical_alignment="bottom")
    query = f1.text_input("Search", placeholder="Name, brand, SKU or code", key="pm_query")
    category = f2.selectbox("Category", ["All categories", *config.CATEGORIES], key="pm_category")
    stock = f3.selectbox("Stock", ["Any", "In stock", "Out of stock"], key="pm_stock")
    show_hidden = f4.toggle("Show hidden", key="pm_hidden", help="Also list products hidden from customers.")

    signature = hashlib.md5(f"{query}|{category}|{stock}|{show_hidden}".encode()).hexdigest()[:8]
    page = st.session_state.get(f"pm_page_{signature}", 1)

    try:
        result = client.list_products(
            q=query.strip() or None,
            category=None if category == "All categories" else category,
            in_stock={"Any": None, "In stock": "true", "Out of stock": "false"}[stock],
            include_inactive="true" if show_hidden else None,
            sort_by="name", page=page, page_size=15,
        )
    except ApiError as exc:
        show_error(exc)
        return

    items = result["items"]
    st.caption(f"{result['total']} product{'s' if result['total'] != 1 else ''}")
    if not items:
        st.info("No products match these filters. Clear the search or add a product in the next tab.")
    else:
        frame = pd.DataFrame([{
            "Code": p["product_code"], "Name": p["product_name"], "Brand": p["brand"], "Category": p["category"],
            "Price": format_inr(p["price"]), "Stock": p["stock_quantity"],
            "Status": "Visible" if p["is_active"] else "Hidden",
        } for p in items])
        st.dataframe(frame, hide_index=True, use_container_width=True)
        if result["pages"] > 1:
            st.number_input("Page", 1, result["pages"], page, key=f"pm_page_{signature}")

        st.divider()
        by_code = {p["product_code"]: p for p in items}
        chosen = st.selectbox(
            "Edit a product", list(by_code), key="pm_chosen", index=None, placeholder="Choose a product from the list above",
            format_func=lambda code: f"{code} · {by_code[code]['product_name']}")
        if chosen:
            product = by_code[chosen]
            key = f"{product['id']}_{product['updated_at']}"     # form resets after every save
            with st.form(f"edit_{key}"):
                st.subheader(product["product_name"])
                p1, p2 = st.columns(2)
                price = p1.number_input("Price (₹)", min_value=0.01, max_value=10_000_000.0, step=1.0,
                                        value=float(product["price"]), format="%.2f")
                stock_qty = p2.number_input("Stock quantity", min_value=0, max_value=1_000_000, step=1,
                                            value=int(product["stock_quantity"]))
                name = st.text_input("Product name", value=product["product_name"], max_chars=200)
                b1, b2, b3 = st.columns(3)
                brand = b1.text_input("Brand", value=product["brand"], max_chars=100)
                cats = category_options(config.CATEGORIES, product["category"])
                category_value = b2.selectbox("Category", cats, index=cats.index(product["category"]))
                sku = b3.text_input("SKU", value=product["sku"])
                description = st.text_area("Description", value=product["description"], height=110, max_chars=5000)
                image_url = st.text_input("Image URL", value=product["image_url"] or "")
                specs_text = st.text_area("Specifications (JSON)", value=specs_to_text(product["specifications"]), height=140)
                active = st.checkbox("Visible to customers", value=product["is_active"])
                save = st.form_submit_button("Save changes", type="primary")

            if save:
                try:
                    edited = {"price": price, "stock_quantity": int(stock_qty), "product_name": name.strip(),
                              "brand": brand.strip(), "category": category_value, "sku": sku.strip(),
                              "description": description.strip(), "image_url": image_url.strip(),
                              "specifications": parse_specs(specs_text), "is_active": active}
                    changes = changed_fields(product, edited)
                    if not changes:
                        st.info("Nothing was changed.")
                    else:
                        client.update_product(product["id"], changes)
                        flash(f"Saved {product['product_code']}: {', '.join(changes)}")
                        st.rerun()
                except ValueError as exc:
                    st.error(str(exc))
                except ApiError as exc:
                    show_error(exc)

            with st.expander("Delete this product"):
                st.write("Hiding keeps the product and its history; untick “Visible to customers” above to hide it. "
                         "Deleting for good cannot be undone.")
                confirm = st.checkbox("I understand this cannot be undone", key=f"confirm_delete_{key}")
                if st.button("Delete permanently", disabled=not confirm, key=f"delete_{key}"):
                    try:
                        client.delete_product(product["id"], permanent=True)
                        flash(f"Deleted {product['product_code']}")
                        st.rerun()
                    except ApiError as exc:
                        show_error(exc)

with products_tab:
    products_panel()

# ============================================================================= add
with add_tab:
    nonce = st.session_state.setdefault("pm_add_nonce", 0)
    k = lambda name: f"add_{name}_{nonce}"        # noqa: E731  (a new key empties the form after a save)
    with st.form(f"add_product_{nonce}"):
        c1, c2 = st.columns(2)
        code = c1.text_input("Product code", key=k("code"), placeholder="PRD-101", help="Letters, digits, dot, dash. Cannot be changed later.")
        new_sku = c2.text_input("SKU", key=k("sku"), placeholder="ELC-0101")
        new_name = st.text_input("Product name", key=k("name"), max_chars=200)
        c3, c4 = st.columns(2)
        new_brand = c3.text_input("Brand", key=k("brand"), max_chars=100)
        new_category = c4.selectbox("Category", config.CATEGORIES, key=k("category"))
        new_description = st.text_area("Description", key=k("description"), height=100, max_chars=5000,
                                       help="At least 10 characters. The chatbot uses this to answer questions.")
        c5, c6 = st.columns(2)
        new_price = c5.number_input("Price (₹)", min_value=0.0, max_value=10_000_000.0, step=1.0, format="%.2f", key=k("price"))
        new_stock = c6.number_input("Stock quantity", min_value=0, max_value=1_000_000, step=1, key=k("stock"))
        new_image = st.text_input("Image URL (optional)", key=k("image"))
        new_specs = st.text_area("Specifications (JSON, optional)", key=k("specs"), height=100,
                                 placeholder='{"color": "Black", "warranty": "1 year"}')
        new_active = st.checkbox("Visible to customers", value=True, key=k("active"))
        create = st.form_submit_button("Add product", type="primary")

    if create:
        try:
            created = client.create_product({
                "product_code": code.strip(), "sku": new_sku.strip(), "product_name": new_name.strip(),
                "brand": new_brand.strip(), "category": new_category, "description": new_description.strip(),
                "price": round(float(new_price), 2), "stock_quantity": int(new_stock),
                "specifications": parse_specs(new_specs), "image_url": new_image.strip() or None,
                "is_active": new_active,
            })
            st.session_state["pm_add_nonce"] = nonce + 1
            flash(f"Added {created['product_name']} ({created['product_code']})")
            st.rerun()
        except ValueError as exc:
            st.error(str(exc))
        except ApiError as exc:
            show_error(exc)

# ============================================================================ import
with import_tab:
    st.write("Upload a CSV to add many products at once. Products are matched by **product_id**, so uploading "
             "the same file again updates prices and stock instead of creating duplicates.")
    st.download_button("Download a CSV template", SAMPLE_CSV, file_name="products_template.csv", mime="text/csv")
    upload = st.file_uploader("CSV file", type=["csv"], key="pm_csv")
    if upload is not None and st.button("Import products", type="primary", key="pm_import"):
        try:
            with st.spinner("Importing…"):
                report = client.import_products(upload.name, upload.getvalue())
            st.session_state["import_report"] = report
        except ApiError as exc:
            show_error(exc)

    report = st.session_state.get("import_report")
    if report:
        if report["status"] == "failed":
            st.error("Nothing was imported. Fix the problems below and upload the file again.")
        elif report["status"] == "completed_with_errors":
            st.warning("Some rows were imported. The rows listed below were skipped.")
        else:
            st.success("Import complete.")
        m1, m2, m3, m4 = st.columns(4)
        m1.metric("Rows in file", report["total_rows"])
        m2.metric("Added", report["created"])
        m3.metric("Updated", report["updated"])
        m4.metric("Skipped", report["failed"])
        if report["errors"]:
            st.dataframe(pd.DataFrame([{"Line": e.get("row"), "Product": e.get("product_code"),
                                        "Field": e.get("field"), "Problem": e["message"]} for e in report["errors"]]),
                         hide_index=True, use_container_width=True)
            if report.get("errors_truncated"):
                st.caption("Only the first problems are shown.")
