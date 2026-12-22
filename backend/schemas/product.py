"""
backend/schemas/product.py  --  ShopMind AI

Pydantic models describe the exact shape of data the API accepts and returns.
FastAPI uses them to validate every request automatically and to build the
interactive documentation at /docs.

  ProductCreate   what you send to add a product
  ProductUpdate   what you send to change one (every field optional)
  ProductOut      what the API returns
  ProductFilters  the query string of GET /products
  ImportResult    the report returned after a CSV import
"""

from datetime import datetime
from decimal import Decimal
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

# Letters, digits, dot, underscore, hyphen. 2 to 40 characters.
CODE_PATTERN = r"^[A-Za-z0-9][A-Za-z0-9._-]{1,39}$"
URL_PATTERN = r"^https?://\S+$"

MAX_SPEC_ENTRIES = 50
MAX_SPEC_VALUE_LENGTH = 500


def _check_specifications(value: dict[str, Any]) -> dict[str, Any]:
    """Specifications must be a flat object of simple values."""
    if len(value) > MAX_SPEC_ENTRIES:
        raise ValueError(f"at most {MAX_SPEC_ENTRIES} specification entries are allowed")
    for key, item in value.items():
        if not isinstance(key, str) or not 1 <= len(key) <= 60:
            raise ValueError("specification names must be text of 1 to 60 characters")
        if isinstance(item, (dict, list)):
            raise ValueError(f"specification '{key}' must be a simple value, not a list or object")
        if isinstance(item, str) and len(item) > MAX_SPEC_VALUE_LENGTH:
            raise ValueError(f"specification '{key}' is longer than {MAX_SPEC_VALUE_LENGTH} characters")
    return value


def _empty_to_none(value: Any) -> Any:
    return None if isinstance(value, str) and value.strip() == "" else value


# ---------------------------------------------------------------------------
# Input models
# ---------------------------------------------------------------------------
class ProductCreate(BaseModel):
    # extra="forbid": a typo such as "prise" is an error instead of being ignored.
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    product_code: str = Field(pattern=CODE_PATTERN, examples=["PRD-101"])
    sku: str = Field(pattern=CODE_PATTERN, examples=["ELC-0021"])
    product_name: str = Field(min_length=2, max_length=200)
    brand: str = Field(min_length=1, max_length=100)
    category: str = Field(min_length=1, max_length=100, examples=["Electronics"])
    description: str = Field(min_length=10, max_length=5000)
    price: Decimal = Field(gt=0, le=Decimal("10000000"), max_digits=10, decimal_places=2)
    stock_quantity: int = Field(ge=0, le=1_000_000)
    specifications: dict[str, Any] = Field(default_factory=dict)
    image_url: str | None = Field(default=None, max_length=500, pattern=URL_PATTERN)
    is_active: bool = True

    _clean_image = field_validator("image_url", mode="before")(_empty_to_none)

    @field_validator("specifications")
    @classmethod
    def _specs(cls, value: dict[str, Any]) -> dict[str, Any]:
        return _check_specifications(value)


class ProductUpdate(BaseModel):
    """Send only the fields you want to change. product_code can never change."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    sku: str | None = Field(default=None, pattern=CODE_PATTERN)
    product_name: str | None = Field(default=None, min_length=2, max_length=200)
    brand: str | None = Field(default=None, min_length=1, max_length=100)
    category: str | None = Field(default=None, min_length=1, max_length=100)
    description: str | None = Field(default=None, min_length=10, max_length=5000)
    price: Decimal | None = Field(default=None, gt=0, le=Decimal("10000000"), max_digits=10, decimal_places=2)
    stock_quantity: int | None = Field(default=None, ge=0, le=1_000_000)
    specifications: dict[str, Any] | None = None
    image_url: str | None = Field(default=None, max_length=500, pattern=URL_PATTERN)
    is_active: bool | None = None

    _clean_image = field_validator("image_url", mode="before")(_empty_to_none)

    @field_validator("specifications")
    @classmethod
    def _specs(cls, value: dict[str, Any] | None) -> dict[str, Any] | None:
        return None if value is None else _check_specifications(value)

    @model_validator(mode="after")
    def _something_to_change(self) -> "ProductUpdate":
        if not self.model_fields_set:
            raise ValueError("send at least one field to update")
        # Required database columns cannot be set to null.
        for name in self.model_fields_set:
            if name != "image_url" and getattr(self, name) is None:
                raise ValueError(f"{name} cannot be null")
        return self


class ProductFilters(BaseModel):
    """Query-string options for GET /products."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    q: str | None = Field(default=None, max_length=200, description="Search name, brand, description, SKU or code")
    category: str | None = Field(default=None, max_length=100)
    brand: str | None = Field(default=None, max_length=100)
    min_price: Decimal | None = Field(default=None, ge=0, le=Decimal("10000000"))
    max_price: Decimal | None = Field(default=None, ge=0, le=Decimal("10000000"))
    in_stock: bool | None = Field(default=None, description="true = only in stock, false = only out of stock")
    include_inactive: bool = Field(default=False, description="Also show deactivated (hidden) products")
    sort_by: Literal["relevance", "name", "price", "stock", "created"] | None = None
    order: Literal["asc", "desc"] = "asc"
    page: int = Field(default=1, ge=1, le=100_000)
    page_size: int = Field(default=20, ge=1, le=100)

    _clean_text = field_validator("q", "category", "brand", mode="before")(_empty_to_none)

    @model_validator(mode="after")
    def _check_ranges(self) -> "ProductFilters":
        if self.min_price is not None and self.max_price is not None and self.min_price > self.max_price:
            raise ValueError("min_price cannot be greater than max_price")
        if self.sort_by == "relevance" and not self.q:
            raise ValueError("sort_by=relevance needs a search term (q)")
        return self


# ---------------------------------------------------------------------------
# Output models
# ---------------------------------------------------------------------------
class ProductOut(BaseModel):
    id: UUID
    product_code: str
    sku: str
    product_name: str
    brand: str
    category: str
    description: str
    price: float
    stock_quantity: int
    in_stock: bool
    specifications: dict[str, Any]
    image_url: str | None
    is_active: bool
    created_at: datetime
    updated_at: datetime


class ProductList(BaseModel):
    items: list[ProductOut]
    total: int
    page: int
    page_size: int
    pages: int


class DeleteResult(BaseModel):
    id: UUID
    product_code: str
    deleted: bool = True
    permanent: bool


# ---------------------------------------------------------------------------
# CSV import report
# ---------------------------------------------------------------------------
class ImportRowError(BaseModel):
    row: int | None = Field(default=None, description="Line number in the CSV file (the header is line 1)")
    product_code: str | None = None
    field: str | None = None
    message: str


class ImportResult(BaseModel):
    import_id: UUID | None = None
    file_name: str
    status: Literal["completed", "completed_with_errors", "failed"]
    total_rows: int
    created: int
    updated: int
    failed: int
    errors: list[ImportRowError]
    errors_truncated: bool = False
