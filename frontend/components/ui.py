"""
frontend/components/ui.py  --  ShopMind AI (Phase 8)

Small reusable pieces: money formatting, product cards, source lists and
error display.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Any

import streamlit as st

from frontend.api_client import ApiError

LOW_STOCK_LIMIT = 5


# --------------------------------------------------------------------- formatting
def format_inr(value: Any) -> str:
    """2799 -> ₹2,799 ; 123456 -> ₹1,23,456 ; 99.5 -> ₹99.50 (Indian digit grouping)."""
    amount = Decimal(str(value)).quantize(Decimal("0.01"))
    whole, _, cents = f"{amount:.2f}".partition(".")
    if len(whole) > 3:
        head, tail = whole[:-3], whole[-3:]
        groups: list[str] = []
        while len(head) > 2:
            groups.insert(0, head[-2:])
            head = head[:-2]
        if head:
            groups.insert(0, head)
        whole = ",".join(groups + [tail])
    return f"₹{whole}" if cents == "00" else f"₹{whole}.{cents}"


def stock_badge(quantity: int) -> tuple[str, str]:
    """(label, colour) for st.badge."""
    if quantity <= 0:
        return "Out of stock", "red"
    if quantity <= LOW_STOCK_LIMIT:
        return f"Only {quantity} left", "orange"
    return "In stock", "green"


def show_error(exc: ApiError) -> None:
    st.error(exc.message)


# -------------------------------------------------------------------- chat pieces
def product_cards(products: list[dict]) -> None:
    for product in products:
        with st.container(border=True):
            image_col, text_col = st.columns([1, 5], vertical_alignment="center")
            with image_col:
                if product.get("image_url"):
                    st.image(product["image_url"], width=72)
            with text_col:
                st.markdown(f"**{product['product_name']}**")
                st.caption(f"{product['brand']} · {product['category']} · {product['product_code']}")
                label, colour = stock_badge(product["stock_quantity"])
                price_col, badge_col = st.columns([1, 2])
                price_col.markdown(f"#### {format_inr(product['price'])}")
                with badge_col:
                    st.badge(label, color=colour)

