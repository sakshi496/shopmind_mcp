"""
validate_products.py  --  ShopMind AI, Phase 1

Validates data/raw/products.csv. If every check passes, a cleaned copy is
written to data/processed/products_cleaned.csv.

Run from the project root:
    python data/scripts/validate_products.py
    python data/scripts/validate_products.py --input some_other.csv --no-write
"""

import argparse
import json
import sys
from pathlib import Path

import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_INPUT = PROJECT_ROOT / "data" / "raw" / "products.csv"
DEFAULT_OUTPUT = PROJECT_ROOT / "data" / "processed" / "products_cleaned.csv"

REQUIRED_COLUMNS = [
    "product_id", "sku", "product_name", "brand", "category", "description",
    "price", "stock_quantity", "specifications", "image_url", "is_active",
]

EXPECTED_DISTRIBUTION = {
    "Electronics": 20,
    "Clothing": 20,
    "Home & Kitchen": 15,
    "Beauty & Personal Care": 15,
    "Sports & Fitness": 15,
    "Accessories": 15,
}
EXPECTED_TOTAL = 100
MIN_DESCRIPTION_LENGTH = 30
MIN_SPEC_KEYS = 3


def validate(df: pd.DataFrame) -> list[str]:
    """Return a list of error messages. An empty list means the data is valid."""
    errors: list[str] = []

    # ---- 1. Columns -------------------------------------------------------
    missing = [c for c in REQUIRED_COLUMNS if c not in df.columns]
    if missing:
        return [f"Missing required columns: {missing}"]

    # ---- 2. Row count -----------------------------------------------------
    if len(df) != EXPECTED_TOTAL:
        errors.append(f"Expected {EXPECTED_TOTAL} products, found {len(df)}.")

    # ---- 3. Empty values in text columns ----------------------------------
    text_cols = ["product_id", "sku", "product_name", "brand", "category",
                 "description", "specifications", "image_url"]
    for col in text_cols:
        blank = df[col].isna() | (df[col].astype(str).str.strip() == "")
        for idx in df.index[blank]:
            errors.append(f"Row {idx + 2}: '{col}' is empty.")

    # ---- 4. Unique IDs and SKUs -------------------------------------------
    for col in ("product_id", "sku"):
        dupes = df[df[col].duplicated(keep=False)][col].unique()
        if len(dupes):
            errors.append(f"Duplicate {col} values: {list(dupes)}")

    # ---- 5. Duplicate products (same name + brand) ------------------------
    dup_mask = df.duplicated(subset=["product_name", "brand"], keep=False)
    if dup_mask.any():
        names = df.loc[dup_mask, "product_name"].unique()
        errors.append(f"Duplicate products (same name and brand): {list(names)}")

    # ---- 6. Category distribution -----------------------------------------
    unknown = set(df["category"].unique()) - set(EXPECTED_DISTRIBUTION)
    if unknown:
        errors.append(f"Unknown categories: {sorted(unknown)}")
    counts = df["category"].value_counts().to_dict()
    for category, expected in EXPECTED_DISTRIBUTION.items():
        actual = counts.get(category, 0)
        if actual != expected:
            errors.append(f"Category '{category}': expected {expected}, found {actual}.")

    # ---- 7. Price ---------------------------------------------------------
    prices = pd.to_numeric(df["price"], errors="coerce")
    for idx in df.index[prices.isna()]:
        errors.append(f"Row {idx + 2}: price '{df.at[idx, 'price']}' is not numeric.")
    for idx in df.index[prices.notna() & (prices <= 0)]:
        errors.append(f"Row {idx + 2}: price must be greater than 0 (got {prices[idx]}).")

    # ---- 8. Stock ---------------------------------------------------------
    stock = pd.to_numeric(df["stock_quantity"], errors="coerce")
    for idx in df.index[stock.isna()]:
        errors.append(f"Row {idx + 2}: stock_quantity '{df.at[idx, 'stock_quantity']}' is not numeric.")
    valid_stock = stock.dropna()
    for idx in valid_stock.index[valid_stock < 0]:
        errors.append(f"Row {idx + 2}: stock_quantity cannot be negative (got {stock[idx]}).")
    for idx in valid_stock.index[valid_stock % 1 != 0]:
        errors.append(f"Row {idx + 2}: stock_quantity must be a whole number (got {stock[idx]}).")

    # ---- 9. Descriptions --------------------------------------------------
    short = df["description"].astype(str).str.len() < MIN_DESCRIPTION_LENGTH
    for idx in df.index[short]:
        errors.append(f"Row {idx + 2}: description is too short to be meaningful.")

    # ---- 10. Specifications must be a JSON object with enough keys --------
    for idx, raw in df["specifications"].items():
        try:
            specs = json.loads(raw)
        except (TypeError, json.JSONDecodeError):
            errors.append(f"Row {idx + 2}: specifications is not valid JSON.")
            continue
        if not isinstance(specs, dict) or len(specs) < MIN_SPEC_KEYS:
            errors.append(
                f"Row {idx + 2}: specifications must be a JSON object with "
                f"at least {MIN_SPEC_KEYS} entries."
            )

    # ---- 11. Image URL ----------------------------------------------------
    bad_url = ~df["image_url"].astype(str).str.startswith(("http://", "https://"))
    for idx in df.index[bad_url]:
        errors.append(f"Row {idx + 2}: image_url must start with http:// or https://.")

    # ---- 12. is_active ----------------------------------------------------
    allowed = {"true", "false"}
    bad_flag = ~df["is_active"].astype(str).str.lower().isin(allowed)
    for idx in df.index[bad_flag]:
        errors.append(f"Row {idx + 2}: is_active must be True or False.")

    return errors


def clean(df: pd.DataFrame) -> pd.DataFrame:
    """Normalise a validated DataFrame (trim text, fix dtypes)."""
    out = df.copy()
    for col in ["product_id", "sku", "product_name", "brand", "category",
                "description", "image_url"]:
        out[col] = out[col].astype(str).str.strip()
    out["price"] = pd.to_numeric(out["price"]).round(2)
    out["stock_quantity"] = pd.to_numeric(out["stock_quantity"]).astype(int)
    out["is_active"] = out["is_active"].astype(str).str.lower().eq("true")
    return out[REQUIRED_COLUMNS]


def main() -> int:
    parser = argparse.ArgumentParser(description="Validate the ShopMind product CSV.")
    parser.add_argument("--input", type=Path, default=DEFAULT_INPUT)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--no-write", action="store_true",
                        help="Validate only; do not write the cleaned CSV.")
    args = parser.parse_args()

    if not args.input.exists():
        print(f"ERROR: {args.input} not found. Run generate_products.py first.")
        return 1

    df = pd.read_csv(args.input, dtype=str, keep_default_na=False)
    errors = validate(df)

    print(f"Validating {args.input}")
    print("-" * 60)

    if errors:
        print(f"FAILED: {len(errors)} problem(s) found:\n")
        for message in errors:
            print(f"  - {message}")
        return 1

    cleaned = clean(df)
    print("PASSED: all checks succeeded.\n")
    print(f"  Total products : {len(cleaned)}")
    print(f"  Unique IDs     : {cleaned['product_id'].nunique()}")
    print(f"  Unique SKUs    : {cleaned['sku'].nunique()}")
    print(f"  Price range    : Rs {cleaned['price'].min():,.0f} - Rs {cleaned['price'].max():,.0f}")
    print(f"  Out of stock   : {(cleaned['stock_quantity'] == 0).sum()}")
    print(f"  Low stock (<=5): {((cleaned['stock_quantity'] > 0) & (cleaned['stock_quantity'] <= 5)).sum()}")
    print("\n  Category distribution:")
    for category in EXPECTED_DISTRIBUTION:
        print(f"    {category:<24} {(cleaned['category'] == category).sum():>3}")

    if not args.no_write:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        cleaned.to_csv(args.output, index=False, encoding="utf-8")
        print(f"\n  Cleaned file written to {args.output}")

    return 0


if __name__ == "__main__":
    sys.exit(main())
