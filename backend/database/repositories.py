"""
backend/database/repositories.py  --  ShopMind AI

The ONLY place that talks SQL for products, categories and imports.
Services call these methods; they never write SQL themselves.

Security: every user-supplied value is passed as a query PARAMETER
(%(name)s). Only fixed strings from models.py are ever placed into SQL text.
"""

from typing import Any
from uuid import UUID

import psycopg
from psycopg.types.json import Jsonb

from backend.database.models import (
    PRODUCT_COUNT,
    PRODUCT_SELECT,
    SORT_COLUMNS,
    SORT_DIRECTIONS,
    UPDATABLE_COLUMNS,
)
from backend.schemas.product import ProductFilters

Row = dict[str, Any]

INSERT_SQL = """
insert into public.products
    (product_code, sku, product_name, brand, category_id, description,
     price, stock_quantity, specifications, image_url, is_active)
values
    (%(product_code)s, %(sku)s, %(product_name)s, %(brand)s, %(category_id)s, %(description)s,
     %(price)s, %(stock_quantity)s, %(specifications)s, %(image_url)s, %(is_active)s)
"""

# Used by CSV import: insert a new product, or update the one with the same product_code.
UPSERT_SQL = INSERT_SQL + """
on conflict (product_code) do update set
    sku            = excluded.sku,
    product_name   = excluded.product_name,
    brand          = excluded.brand,
    category_id    = excluded.category_id,
    description    = excluded.description,
    price          = excluded.price,
    stock_quantity = excluded.stock_quantity,
    specifications = excluded.specifications,
    image_url      = excluded.image_url,
    is_active      = excluded.is_active
"""


def _like_pattern(text: str) -> str:
    """Turn user text into a LIKE pattern, so that % and _ typed by the user are literal."""
    escaped = text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"


def _with_jsonb(params: dict[str, Any]) -> dict[str, Any]:
    """Wrap the specifications dict so psycopg stores it as JSONB."""
    prepared = dict(params)
    if "specifications" in prepared and prepared["specifications"] is not None:
        prepared["specifications"] = Jsonb(prepared["specifications"])
    return prepared


class CategoryRepository:
    def __init__(self, conn: psycopg.Connection):
        self.conn = conn

    def name_to_id(self) -> dict[str, UUID]:
        """{'electronics': <uuid>, ...}  keys are lower-case for case-insensitive lookup."""
        rows = self.conn.execute("select id, name from public.categories").fetchall()
        return {row["name"].lower(): row["id"] for row in rows}

    def names(self) -> list[str]:
        rows = self.conn.execute("select name from public.categories order by name").fetchall()
        return [row["name"] for row in rows]


class ProductRepository:
    def __init__(self, conn: psycopg.Connection):
        self.conn = conn

    # ------------------------------------------------------------- reading
    @staticmethod
    def _where(filters: ProductFilters) -> tuple[str, dict[str, Any]]:
        clauses: list[str] = []
        params: dict[str, Any] = {}

        if not filters.include_inactive:
            clauses.append("p.is_active")
        if filters.category:
            clauses.append("lower(c.name) = lower(%(category)s)")
            params["category"] = filters.category
        if filters.brand:
            clauses.append("lower(p.brand) = lower(%(brand)s)")
            params["brand"] = filters.brand
        if filters.min_price is not None:
            clauses.append("p.price >= %(min_price)s")
            params["min_price"] = filters.min_price
        if filters.max_price is not None:
            clauses.append("p.price <= %(max_price)s")
            params["max_price"] = filters.max_price
        if filters.in_stock is True:
            clauses.append("p.stock_quantity > 0")
        elif filters.in_stock is False:
            clauses.append("p.stock_quantity = 0")
        if filters.q:
            params["q"] = filters.q
            params["like"] = _like_pattern(filters.q)
            clauses.append(
                "(p.search_vector @@ websearch_to_tsquery('english', %(q)s)"
                " or p.product_name ilike %(like)s escape '\\'"
                " or p.brand ilike %(like)s escape '\\'"
                " or p.sku ilike %(like)s escape '\\'"
                " or p.product_code ilike %(like)s escape '\\')"
            )

        where = ("where " + " and ".join(clauses)) if clauses else ""
        return where, params

    @staticmethod
    def _order_by(filters: ProductFilters) -> str:
        direction = SORT_DIRECTIONS[filters.order]
        sort_by = filters.sort_by or ("relevance" if filters.q else "name")
        if sort_by == "relevance":
            return "ts_rank(p.search_vector, websearch_to_tsquery('english', %(q)s)) desc, p.product_name asc, p.id"
        return f"{SORT_COLUMNS[sort_by]} {direction}, p.id"

    def search(self, filters: ProductFilters) -> tuple[list[Row], int]:
        where, params = self._where(filters)
        order_by = self._order_by(filters)

        total = self.conn.execute(f"{PRODUCT_COUNT} {where}", params).fetchone()["total"]

        params = {**params, "limit": filters.page_size, "offset": (filters.page - 1) * filters.page_size}
        rows = self.conn.execute(
            f"{PRODUCT_SELECT} {where} order by {order_by} limit %(limit)s offset %(offset)s", params
        ).fetchall()
        return rows, total

    def get_by_id(self, product_id: UUID) -> Row | None:
        return self.conn.execute(f"{PRODUCT_SELECT} where p.id = %s", (product_id,)).fetchone()

    def get_by_identifier(self, identifier: str) -> Row | None:
        """Look a product up by its UUID, or by its product_code such as 'PRD-001'."""
        try:
            return self.get_by_id(UUID(identifier))
        except ValueError:
            return self.conn.execute(
                f"{PRODUCT_SELECT} where p.product_code = %s", (identifier,)
            ).fetchone()

    # ------------------------------------------------------------- writing
    def insert(self, values: dict[str, Any]) -> UUID:
        row = self.conn.execute(INSERT_SQL + " returning id", _with_jsonb(values)).fetchone()
        return row["id"]

    def update(self, product_id: UUID, changes: dict[str, Any]) -> None:
        """changes: {column: value}. Column names are checked against an allow-list."""
        unknown = set(changes) - set(UPDATABLE_COLUMNS)
        if unknown or not changes:
            raise ValueError(f"invalid update columns: {sorted(unknown)}")
        assignments = ", ".join(f"{UPDATABLE_COLUMNS[col]} = %({col})s" for col in changes)
        params = _with_jsonb(changes) | {"product_id": product_id}
        self.conn.execute(f"update public.products set {assignments} where id = %(product_id)s", params)

    def delete(self, product_id: UUID) -> None:
        self.conn.execute("delete from public.products where id = %s", (product_id,))

    # ------------------------------------------------------- bulk (import)
    def existing_skus_by_code(self, codes: list[str]) -> dict[str, str]:
        rows = self.conn.execute(
            "select product_code, sku from public.products where product_code = any(%s)", (codes,)
        ).fetchall()
        return {row["product_code"]: row["sku"] for row in rows}

    def sku_owners(self, skus: list[str]) -> dict[str, str]:
        rows = self.conn.execute(
            "select sku, product_code from public.products where sku = any(%s)", (skus,)
        ).fetchall()
        return {row["sku"]: row["product_code"] for row in rows}

    def upsert_many(self, rows: list[dict[str, Any]]) -> None:
        with self.conn.cursor() as cur:
            cur.executemany(UPSERT_SQL, [_with_jsonb(row) for row in rows])


class ImportRepository:
    def __init__(self, conn: psycopg.Connection):
        self.conn = conn

    def record(
        self,
        *,
        file_name: str,
        status: str,
        total_rows: int,
        success_count: int,
        failed_count: int,
        errors: list[dict[str, Any]],
    ) -> UUID:
        row = self.conn.execute(
            """
            insert into public.product_imports
                (file_name, status, total_rows, success_count, failed_count, errors, completed_at)
            values (%s, %s, %s, %s, %s, %s, now())
            returning id
            """,
            (file_name, status, total_rows, success_count, failed_count, Jsonb(errors)),
        ).fetchone()
        return row["id"]


DOCUMENT_SELECT = """
select d.id, d.title, d.file_name, c.name as category, d.status, d.error_message, d.page_count,
       d.chunk_count, d.version, d.file_size_bytes, d.content_hash, d.storage_path, d.is_active,
       d.created_at, d.updated_at, d.processed_at,
       (d.status in ('pending', 'processing') and d.updated_at > now() - interval '10 minutes') as is_busy
from public.documents d
left join public.categories c on c.id = d.category_id
"""


class DocumentRepository:
    def __init__(self, conn: psycopg.Connection):
        self.conn = conn

    def get(self, document_id: UUID) -> Row | None:
        return self.conn.execute(f"{DOCUMENT_SELECT} where d.id = %s", (document_id,)).fetchone()

    def get_by_path(self, bucket: str, storage_path: str) -> Row | None:
        return self.conn.execute(
            f"{DOCUMENT_SELECT} where d.storage_bucket = %s and d.storage_path = %s", (bucket, storage_path)
        ).fetchone()

    def list_all(self) -> list[Row]:
        return self.conn.execute(f"{DOCUMENT_SELECT} order by c.name nulls last, d.file_name").fetchall()

    def category_ids(self) -> dict[str, UUID]:
        """Lookup by lower-case name AND by slug."""
        rows = self.conn.execute("select id, name, slug from public.categories").fetchall()
        lookup: dict[str, UUID] = {}
        for row in rows:
            lookup[row["name"].lower()] = row["id"]
            lookup[row["slug"]] = row["id"]
        return lookup

    def insert(self, *, bucket: str, storage_path: str, file_name: str, title: str, category_id: UUID | None,
               size: int, content_hash: str, page_count: int) -> UUID:
        row = self.conn.execute(
            """
            insert into public.documents
                (category_id, title, file_name, storage_bucket, storage_path, file_size_bytes,
                 content_hash, page_count, status)
            values (%s, %s, %s, %s, %s, %s, %s, %s, 'pending')
            returning id
            """,
            (category_id, title, file_name, bucket, storage_path, size, content_hash, page_count),
        ).fetchone()
        return row["id"]

    def replace_file(self, document_id: UUID, *, title: str, category_id: UUID | None, size: int,
                     content_hash: str, page_count: int) -> None:
        self.conn.execute(
            """
            update public.documents
               set title = %s, category_id = %s, file_size_bytes = %s, content_hash = %s, page_count = %s,
                   version = version + 1, status = 'pending', error_message = null, is_active = true
             where id = %s
            """,
            (title, category_id, size, content_hash, page_count, document_id),
        )

    def set_status(self, document_id: UUID, status: str, error: str | None = None) -> None:
        self.conn.execute(
            "update public.documents set status = %s, error_message = %s where id = %s",
            (status, error, document_id),
        )

    def set_metadata(self, document_id: UUID, metadata: dict[str, Any]) -> None:
        self.conn.execute(
            "update public.documents set metadata = %s where id = %s", (Jsonb(metadata), document_id)
        )

    def delete(self, document_id: UUID) -> None:
        self.conn.execute("delete from public.documents where id = %s", (document_id,))

    def fail_interrupted(self) -> int:
        """Called at startup: nothing can really be processing then, so these were cut off."""
        cur = self.conn.execute(
            """
            update public.documents
               set status = 'failed', error_message = 'Processing was interrupted. Please reprocess this document.'
             where status in ('pending', 'processing')
            """
        )
        return cur.rowcount


class ChatRepository:
    def __init__(self, conn: psycopg.Connection):
        self.conn = conn

    _SESSION_SELECT = """
        select s.id, s.title, s.created_at, s.last_message_at,
               (select count(*) from public.chat_messages m where m.session_id = s.id) as message_count
        from public.chat_sessions s
    """

    def get_session(self, session_id: UUID, guest_id: str) -> Row | None:
        """Only returns the session if it belongs to this guest."""
        return self.conn.execute(
            f"{self._SESSION_SELECT} where s.id = %s and s.guest_id = %s", (session_id, guest_id)
        ).fetchone()

    def create_session(self, guest_id: str, title: str) -> UUID:
        return self.conn.execute(
            "insert into public.chat_sessions (guest_id, title) values (%s, %s) returning id", (guest_id, title)
        ).fetchone()["id"]

    def add_message(self, session_id: UUID, role: str, content: str,
                    sources: list[dict[str, Any]], metadata: dict[str, Any]) -> None:
        # clock_timestamp() (not now()) so messages in one transaction keep their order.
        self.conn.execute(
            """
            insert into public.chat_messages (session_id, role, content, sources, metadata, created_at)
            values (%s, %s, %s, %s, %s, clock_timestamp())
            """,
            (session_id, role, content, Jsonb(sources), Jsonb(metadata)),
        )

    def recent_messages(self, session_id: UUID, limit: int) -> list[Row]:
        """The last `limit` messages, oldest first."""
        return self.conn.execute(
            """
            select * from (
                select id, role, content, sources, metadata, created_at
                from public.chat_messages where session_id = %s
                order by created_at desc limit %s
            ) latest order by created_at asc
            """,
            (session_id, limit),
        ).fetchall()

    def delete_session(self, session_id: UUID, guest_id: str) -> bool:
        return self.conn.execute("delete from public.chat_sessions where id = %s and guest_id = %s",
                                 (session_id, guest_id)).rowcount == 1

    def list_sessions(self, guest_id: str, limit: int = 50) -> list[Row]:
        return self.conn.execute(
            f"{self._SESSION_SELECT} where s.guest_id = %s order by s.last_message_at desc limit %s",
            (guest_id, limit),
        ).fetchall()


class ProductChangeRepository:
    """The audit log of product changes made through the chatbot (table product_changes)."""

    def __init__(self, conn: psycopg.Connection):
        self.conn = conn

    def record(self, *, guest_id: str, action: str, product_id: UUID, product_code: str,
               before: dict[str, Any] | None, after: dict[str, Any] | None) -> None:
        self.conn.execute(
            """
            insert into public.product_changes (guest_id, action, product_id, product_code, before, after)
            values (%s, %s, %s, %s, %s, %s)
            """,
            (guest_id, action, product_id, product_code,
             Jsonb(before) if before is not None else None,
             Jsonb(after) if after is not None else None),
        )

    def recent(self, limit: int = 20) -> list[Row]:
        return self.conn.execute(
            "select * from public.product_changes order by created_at desc limit %s", (limit,)
        ).fetchall()
