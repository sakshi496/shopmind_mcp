"""Orders: charges, stock and status changes."""

from backend.exceptions import ConflictError
from backend.services import product_service

FROM = {"approved": ["pending"], "rejected": ["pending"], "delivered": ["approved"],
        "cancelled": ["pending", "approved"]}


def quote(conn, codes: list[str], quantities: list[int]) -> dict:
    if not codes or len(codes) != len(quantities) or len(set(codes)) != len(codes) or min(quantities) < 1:
        raise ConflictError("Give each product once, with a quantity of at least 1.")
    items = []
    for code, qty in zip(codes, quantities):
        p = product_service.get_product(conn, code)
        if p.stock_quantity < qty:
            raise ConflictError(f"Only {p.stock_quantity} of {p.product_name} in stock.")
        items.append({"id": str(p.id), "name": p.product_name, "price": float(p.price), "qty": qty})
    subtotal = sum(i["price"] * i["qty"] for i in items)
    total = round(subtotal + 40 + (49 if subtotal < 999 else 0), 2)     # COD fee + delivery
    if total > 10_000:
        raise ConflictError("Cash on Delivery is limited to ₹10,000 per order.")
    return {"items": items, "total": total}


def place(conn, owner, codes, quantities, name, phone, address) -> str:
    with conn.transaction():
        q = quote(conn, codes, quantities)
        order_id = conn.execute(
            "insert into public.orders (owner, name, phone, address, total) values (%s,%s,%s,%s,%s) returning id",
            (owner, name, phone, address, q["total"])).fetchone()["id"]
        for i in sorted(q["items"], key=lambda i: i["id"]):
            took = conn.execute("update public.products set stock_quantity = stock_quantity - %s "
                                "where id = %s and stock_quantity >= %s and is_active returning id",
                                (i["qty"], i["id"], i["qty"])).fetchone()
            if not took:
                raise ConflictError(f"{i['name']} just went out of stock.")
            conn.execute("insert into public.order_items values (%s,%s,%s,%s,%s)",
                         (order_id, i["id"], i["name"], i["price"], i["qty"]))
    return str(order_id)


def change(conn, order_id, status: str, owner: str | None = None) -> None:
    with conn.transaction():
        row = conn.execute("update public.orders set status = %s where id = %s and status = any(%s) "
                           "and (%s::text is null or owner = %s) returning id",
                           (status, order_id, FROM[status], owner, owner)).fetchone()
        if not row:
            raise ConflictError("That order was not found, or its status does not allow this.")
        if status in ("cancelled", "rejected"):
            conn.execute("update public.products p set stock_quantity = p.stock_quantity + i.quantity "
                         "from public.order_items i where i.order_id = %s and p.id = i.product_id", (order_id,))


def list_orders(conn, owner: str | None = None) -> list[dict]:
    return conn.execute(
        "select o.id, o.status, o.name, o.phone, o.address, o.total::float as total, o.created_at, "
        "string_agg(i.quantity || ' x ' || i.product_name, ', ') as items "
        "from public.orders o join public.order_items i on i.order_id = o.id "
        "where (%s::text is null or o.owner = %s) group by o.id order by o.created_at desc limit 100",
        (owner, owner)).fetchall()
