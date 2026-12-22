"""
backend/services/import_service.py  --  ShopMind AI

CSV product import.

How it works
  1. Read the file and check the columns.
  2. Validate EVERY row with the same Pydantic model used by manual entry.
     Nothing touches the database yet.
  3. Check the valid rows against the database (unknown category, SKU already
     used by another product).
  4. Write all remaining valid rows in ONE transaction: all or nothing.
  5. Save a report row in product_imports and return it.

Re-importing the same file is safe: products are matched by product_code, so
existing ones are updated instead of duplicated.
"""

import io
import json
import logging
from typing import Any

import pandas as pd
import psycopg
from psycopg import errors as pg_errors
from pydantic import ValidationError

from backend.database.models import ImportStatus
from backend.database.repositories import CategoryRepository, ImportRepository, ProductRepository
from backend.exceptions import ValidationFailedError
from backend.schemas.product import ImportResult, ImportRowError, ProductCreate

logger = logging.getLogger("shopmind.import")

MAX_FILE_BYTES = 5 * 1024 * 1024
MAX_ROWS = 5000
MAX_ERRORS_REPORTED = 200

REQUIRED_COLUMNS = ["product_id", "sku", "product_name", "brand", "category",
                    "description", "price", "stock_quantity"]
OPTIONAL_COLUMNS = ["specifications", "image_url", "is_active"]

# The CSV calls it product_id, the API and database call it product_code.
CSV_TO_API_FIELD = {"product_id": "product_code"}
API_TO_CSV_FIELD = {v: k for k, v in CSV_TO_API_FIELD.items()}

TRUE_WORDS = {"true", "1", "yes", "y"}
FALSE_WORDS = {"false", "0", "no", "n"}


# ---------------------------------------------------------------------------
# Step 1: read the file
# ---------------------------------------------------------------------------
def parse_csv(content: bytes) -> list[dict[str, str]]:
    try:
        df = pd.read_csv(io.BytesIO(content), dtype=str, keep_default_na=False, encoding="utf-8-sig")
    except UnicodeDecodeError as exc:
        raise ValidationFailedError("The file must be a UTF-8 encoded CSV.") from exc
    except pd.errors.EmptyDataError as exc:
        raise ValidationFailedError("The CSV file is empty.") from exc
    except pd.errors.ParserError as exc:
        raise ValidationFailedError(f"The file could not be read as CSV: {exc}") from exc

    df.columns = [str(c).strip().lower() for c in df.columns]
    missing = [c for c in REQUIRED_COLUMNS if c not in df.columns]
    if missing:
        raise ValidationFailedError(
            f"The CSV is missing required column(s): {', '.join(missing)}.",
            extra={"required_columns": REQUIRED_COLUMNS, "optional_columns": OPTIONAL_COLUMNS},
        )
    if len(df) == 0:
        raise ValidationFailedError("The CSV has a header but no product rows.")
    if len(df) > MAX_ROWS:
        raise ValidationFailedError(f"The CSV has {len(df)} rows; the maximum is {MAX_ROWS}.")
    return df.to_dict("records")


# ---------------------------------------------------------------------------
# Step 2: validate one row
# ---------------------------------------------------------------------------
def _row_to_payload(row: dict[str, str]) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "product_code": row["product_id"].strip(),
        "sku": row["sku"].strip(),
        "product_name": row["product_name"].strip(),
        "brand": row["brand"].strip(),
        "category": row["category"].strip(),
        "description": row["description"].strip(),
        "price": row["price"].strip(),
        "stock_quantity": row["stock_quantity"].strip(),
    }

    specs_text = row.get("specifications", "").strip()
    if specs_text:
        try:
            payload["specifications"] = json.loads(specs_text)
        except json.JSONDecodeError as exc:
            raise ValueError("specifications: is not valid JSON") from exc
    else:
        payload["specifications"] = {}

    payload["image_url"] = row.get("image_url", "").strip() or None

    active_text = row.get("is_active", "").strip().lower()
    if active_text == "":
        payload["is_active"] = True
    elif active_text in TRUE_WORDS:
        payload["is_active"] = True
    elif active_text in FALSE_WORDS:
        payload["is_active"] = False
    else:
        raise ValueError("is_active: must be True or False")
    return payload


def _validate_row(row: dict[str, str], line: int) -> tuple[ProductCreate | None, list[ImportRowError]]:
    code = row.get("product_id", "").strip() or None
    try:
        payload = _row_to_payload(row)
        return ProductCreate.model_validate(payload), []
    except ValidationError as exc:
        errors = []
        for item in exc.errors():
            api_field = str(item["loc"][0]) if item["loc"] else None
            errors.append(ImportRowError(
                row=line, product_code=code,
                field=API_TO_CSV_FIELD.get(api_field, api_field), message=item["msg"],
            ))
        return None, errors
    except ValueError as exc:
        field, _, message = str(exc).partition(": ")
        return None, [ImportRowError(row=line, product_code=code, field=field if message else None,
                                     message=message or str(exc))]


# ---------------------------------------------------------------------------
# The whole import
# ---------------------------------------------------------------------------
def import_products(conn: psycopg.Connection, file_name: str, content: bytes) -> ImportResult:
    rows = parse_csv(content)
    total = len(rows)

    errors: list[ImportRowError] = []
    valid: list[tuple[int, ProductCreate]] = []

    # --- Step 2: validate every row, and catch duplicates inside the file ----
    seen_codes: dict[str, int] = {}
    seen_skus: dict[str, int] = {}
    for index, row in enumerate(rows):
        line = index + 2  # line 1 is the header
        product, row_errors = _validate_row(row, line)
        if product is not None:
            if product.product_code in seen_codes:
                row_errors.append(ImportRowError(
                    row=line, product_code=product.product_code, field="product_id",
                    message=f"duplicate product_id in this file (first seen on line {seen_codes[product.product_code]})"))
            if product.sku in seen_skus:
                row_errors.append(ImportRowError(
                    row=line, product_code=product.product_code, field="sku",
                    message=f"duplicate sku in this file (first seen on line {seen_skus[product.sku]})"))
        if row_errors:
            errors.extend(row_errors)
            continue
        seen_codes[product.product_code] = line
        seen_skus[product.sku] = line
        valid.append((line, product))

    # --- Step 3: check valid rows against the database ------------------------
    products_repo = ProductRepository(conn)
    categories = CategoryRepository(conn).name_to_id()
    existing = products_repo.existing_skus_by_code([p.product_code for _, p in valid])
    sku_owner = products_repo.sku_owners([p.sku for _, p in valid])

    to_write: list[dict[str, Any]] = []
    created = updated = 0
    for line, product in valid:
        category_id = categories.get(product.category.lower())
        if category_id is None:
            errors.append(ImportRowError(
                row=line, product_code=product.product_code, field="category",
                message=f"unknown category '{product.category}'. Valid: {', '.join(sorted(categories))}"))
            continue
        owner = sku_owner.get(product.sku)
        if owner is not None and owner != product.product_code:
            errors.append(ImportRowError(
                row=line, product_code=product.product_code, field="sku",
                message=f"sku '{product.sku}' is already used by product {owner}"))
            continue

        if product.product_code in existing:
            updated += 1
        else:
            created += 1
        to_write.append(product.model_dump(exclude={"category"}) | {"category_id": category_id})

    # --- Step 4: write everything in one transaction --------------------------
    status = ImportStatus.COMPLETED
    if to_write:
        try:
            with conn.transaction():
                products_repo.upsert_many(to_write)
        except (pg_errors.IntegrityError, pg_errors.DataError) as exc:
            logger.exception("CSV import rolled back")
            errors.append(ImportRowError(message=f"Database rejected the import, nothing was saved: {exc}"))
            created = updated = 0
            to_write = []

    failed_rows = len({e.row for e in errors if e.row is not None})
    if not to_write:
        status = ImportStatus.FAILED
    elif errors:
        status = ImportStatus.COMPLETED_WITH_ERRORS

    # --- Step 5: save the report ----------------------------------------------
    reported = errors[:MAX_ERRORS_REPORTED]
    with conn.transaction():
        import_id = ImportRepository(conn).record(
            file_name=file_name[:255],
            status=status.value,
            total_rows=total,
            success_count=created + updated,
            failed_count=failed_rows,
            errors=[e.model_dump() for e in reported],
        )

    return ImportResult(
        import_id=import_id,
        file_name=file_name,
        status=status.value,
        total_rows=total,
        created=created,
        updated=updated,
        failed=failed_rows,
        errors=reported,
        errors_truncated=len(errors) > MAX_ERRORS_REPORTED,
    )
