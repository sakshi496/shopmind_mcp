"""
backend/database/models.py  --  ShopMind AI

Constants that describe our tables. We write plain SQL (so you can see exactly
what runs), and keep the shared pieces here so every query agrees on them.

SAFETY RULE: user input is NEVER pasted into SQL text. Values always travel as
query parameters. The only text that is built dynamically (sort columns) comes
from the fixed allow-lists below.
"""

from enum import Enum

# One SELECT that returns a product together with its category NAME.
PRODUCT_SELECT = """
select p.id, p.product_code, p.sku, p.product_name, p.brand,
       c.name as category, p.description, p.price, p.stock_quantity,
       p.specifications, p.image_url, p.is_active, p.created_at, p.updated_at
from public.products p
join public.categories c on c.id = p.category_id
"""

PRODUCT_COUNT = """
select count(*) as total
from public.products p
join public.categories c on c.id = p.category_id
"""

# sort_by value  ->  SQL expression (allow-list, never user text)
SORT_COLUMNS = {
    "name": "p.product_name",
    "price": "p.price",
    "stock": "p.stock_quantity",
    "created": "p.created_at",
}
SORT_DIRECTIONS = {"asc": "asc", "desc": "desc"}

# API field -> database column for partial updates (allow-list)
UPDATABLE_COLUMNS = {
    "sku": "sku",
    "product_name": "product_name",
    "brand": "brand",
    "category_id": "category_id",
    "description": "description",
    "price": "price",
    "stock_quantity": "stock_quantity",
    "specifications": "specifications",
    "image_url": "image_url",
    "is_active": "is_active",
}


class ImportStatus(str, Enum):
    COMPLETED = "completed"
    COMPLETED_WITH_ERRORS = "completed_with_errors"
    FAILED = "failed"
