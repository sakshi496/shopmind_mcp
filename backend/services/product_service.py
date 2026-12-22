"""
backend/services/product_service.py  --  ShopMind AI

Business rules for products. Route files stay thin and call these functions.

Transaction rule: every write happens inside `with conn.transaction():`, which
commits when the block ends, or rolls back completely if anything fails.
"""

import math
from typing import Any

import psycopg
from psycopg import errors as pg_errors

from backend.database.repositories import CategoryRepository, ProductRepository, Row
from backend.exceptions import ConflictError, NotFoundError, ValidationFailedError
from backend.schemas.product import (
    DeleteResult,
    ProductCreate,
    ProductFilters,
    ProductList,
    ProductOut,
    ProductUpdate,
)


def to_out(row: Row) -> ProductOut:
    return ProductOut(**row, in_stock=row["stock_quantity"] > 0)


def _unknown_category(name: str, categories: CategoryRepository) -> ValidationFailedError:
    valid = ", ".join(categories.names())
    return ValidationFailedError(f"Unknown category '{name}'. Valid categories: {valid}.")


def _conflict_from(exc: pg_errors.UniqueViolation) -> ConflictError:
    constraint = (exc.diag.constraint_name or "").lower()
    if "sku" in constraint:
        return ConflictError("A product with this SKU already exists.")
    if "product_code" in constraint:
        return ConflictError("A product with this product_code already exists.")
    return ConflictError()


def _get_row_or_404(repo: ProductRepository, identifier: str) -> Row:
    row = repo.get_by_identifier(identifier)
    if row is None:
        raise NotFoundError(f"Product '{identifier}' was not found.")
    return row


# ---------------------------------------------------------------------------
def list_products(conn: psycopg.Connection, filters: ProductFilters) -> ProductList:
    rows, total = ProductRepository(conn).search(filters)
    return ProductList(
        items=[to_out(r) for r in rows],
        total=total,
        page=filters.page,
        page_size=filters.page_size,
        pages=math.ceil(total / filters.page_size) if total else 0,
    )


def get_product(conn: psycopg.Connection, identifier: str, include_inactive: bool = False) -> ProductOut:
    """Deactivated products look like they do not exist, unless the caller asks for them."""
    row = _get_row_or_404(ProductRepository(conn), identifier)
    if not row["is_active"] and not include_inactive:
        raise NotFoundError(f"Product '{identifier}' was not found.")
    return to_out(row)


def create_product(conn: psycopg.Connection, data: ProductCreate) -> ProductOut:
    products, categories = ProductRepository(conn), CategoryRepository(conn)

    category_id = categories.name_to_id().get(data.category.lower())
    if category_id is None:
        raise _unknown_category(data.category, categories)

    values = data.model_dump(exclude={"category"}) | {"category_id": category_id}
    try:
        with conn.transaction():
            new_id = products.insert(values)
    except pg_errors.UniqueViolation as exc:
        raise _conflict_from(exc) from exc

    return to_out(products.get_by_id(new_id))


def update_product(conn: psycopg.Connection, identifier: str, data: ProductUpdate) -> ProductOut:
    products, categories = ProductRepository(conn), CategoryRepository(conn)
    current = _get_row_or_404(products, identifier)

    changes: dict[str, Any] = data.model_dump(exclude_unset=True)
    if "category" in changes:
        name = changes.pop("category")
        category_id = categories.name_to_id().get(name.lower())
        if category_id is None:
            raise _unknown_category(name, categories)
        changes["category_id"] = category_id

    try:
        with conn.transaction():
            products.update(current["id"], changes)
    except pg_errors.UniqueViolation as exc:
        raise _conflict_from(exc) from exc

    return to_out(products.get_by_id(current["id"]))


def delete_product(conn: psycopg.Connection, identifier: str, permanent: bool) -> DeleteResult:
    """Default: soft delete (product is hidden but kept, and can be reactivated).
    permanent=True removes the row for good."""
    products = ProductRepository(conn)
    current = _get_row_or_404(products, identifier)

    with conn.transaction():
        if permanent:
            products.delete(current["id"])
        else:
            products.update(current["id"], {"is_active": False})

    return DeleteResult(id=current["id"], product_code=current["product_code"], permanent=permanent)
