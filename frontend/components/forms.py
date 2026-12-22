"""
frontend/components/forms.py  --  ShopMind AI (Phase 8)

Pure helpers for the product forms. No Streamlit calls here, so they are easy to test.
"""

import json
from typing import Any

SAMPLE_CSV = (
    "product_id,sku,product_name,brand,category,description,price,stock_quantity,specifications,image_url,is_active\n"
    'PRD-900,ELC-0900,Example Wireless Speaker,SonicWave,Electronics,'
    '"Portable Bluetooth speaker with clear sound and 12 hours of battery life.",1499,25,'
    '"{""color"": ""Black"", ""battery_life"": ""12 hours""}",https://example.com/speaker.png,True\n'
)


def parse_specs(text: str) -> dict[str, Any]:
    """Specifications are typed as JSON. Empty means none. Raises ValueError with a friendly message."""
    text = (text or "").strip()
    if not text:
        return {}
    try:
        value = json.loads(text)
    except json.JSONDecodeError as exc:
        raise ValueError(f"Specifications are not valid JSON (line {exc.lineno}, column {exc.colno}).") from None
    if not isinstance(value, dict):
        raise ValueError('Specifications must be a JSON object, for example {"color": "Black"}.')
    return value


def specs_to_text(specs: dict[str, Any] | None) -> str:
    return json.dumps(specs or {}, indent=2, ensure_ascii=False)


def changed_fields(original: dict[str, Any], edited: dict[str, Any]) -> dict[str, Any]:
    """Only what the person actually changed. The API's update accepts partial bodies."""
    changes: dict[str, Any] = {}
    for key, new in edited.items():
        old = original.get(key)
        if key == "price":
            if round(float(old), 2) != round(float(new), 2):
                changes[key] = round(float(new), 2)
        elif key == "image_url":
            if (old or "") != (new or ""):
                changes[key] = new or None
        elif old != new:
            changes[key] = new
    return changes


def category_options(categories: list[str], current: str | None = None) -> list[str]:
    """The standard categories, plus the product's own if it is something custom."""
    options = list(categories)
    if current and current not in options:
        options.insert(0, current)
    return options
