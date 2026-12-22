"""MCP tools for Twiggy. Each tool wraps the same functions the REST API uses."""
from uuid import UUID

import jwt
from fastapi import HTTPException
from mcp.server.fastmcp import Context, FastMCP

from app import cart, orders
from app.auth import user_id_from_token
from app.constraints import cart_flags, dish_violations, normalise_allergens
from app.db import connect

mcp = FastMCP("twiggy-genie", stateless_http=True, streamable_http_path="/")


def _user_id(ctx: Context) -> int:
    """Per-user auth: the bearer token on the HTTP request identifies the user."""
    request = ctx.request_context.request
    header = request.headers.get("authorization", "") if request else ""
    try:
        return user_id_from_token(header.removeprefix("Bearer ").strip())
    except jwt.PyJWTError:
        raise ValueError("missing or invalid bearer token")


def _with_conn(fn, *args) -> dict:
    """Run one transaction. Refusals raise inside the block, so they roll back."""
    try:
        with connect() as conn:
            return {"ok": True, "result": fn(conn, *args)}
    except HTTPException as e:
        return {"ok": False, "status": e.status_code, "detail": e.detail}


@mcp.tool()
def search_restaurants(ctx: Context, city: str, cuisine: str | None = None,
                       min_rating: float = 0.0, max_price_band: int = 4) -> dict:
    """Open restaurants in a city, optionally filtered by cuisine, rating and price band (1 to 4)."""
    _user_id(ctx)
    pattern = f"%{cuisine}%" if cuisine else None
    with connect() as conn, conn.cursor() as cur:
        cur.execute(
            """SELECT id, name, cuisine, rating, price_band
               FROM restaurants
               WHERE city = %s AND is_open
                 AND (%s::text IS NULL OR cuisine ILIKE %s)
                 AND rating >= %s AND price_band <= %s
               ORDER BY rating DESC NULLS LAST
               LIMIT 20""",
            (city, pattern, pattern, min_rating, max_price_band),
        )
        rows = cur.fetchall()
    return {"restaurants": [
        {"restaurant_id": r[0], "name": r[1], "cuisine": r[2],
         "rating": float(r[3]) if r[3] is not None else None, "price_band": r[4]}
        for r in rows
    ]}


@mcp.tool()
def get_menu(ctx: Context, restaurant_id: str) -> dict:
    """Dishes at a restaurant, each marked allowed or refused for this user's profile."""
    uid = _user_id(ctx)
    with connect() as conn, conn.cursor() as cur:
        cur.execute("SELECT diet, allergens FROM users WHERE id = %s", (uid,))
        diet, user_allergens = cur.fetchone()
        allowed = normalise_allergens(user_allergens)
        cur.execute(
            """SELECT id, name, veg_type, jain_friendly, spice_level,
                      allergens, price, prep_minutes
               FROM dishes WHERE restaurant_id = %s ORDER BY id""",
            (restaurant_id,),
        )
        dishes = []
        for did, name, veg, jain, spice, dish_allergens, price, prep in cur.fetchall():
            reasons = dish_violations(
                {"veg_type": veg, "jain_friendly": jain, "allergens": dish_allergens},
                diet, allowed)
            dishes.append({"dish_id": did, "name": name, "spice_level": spice,
                           "price": float(price), "prep_minutes": prep,
                           "allowed": not reasons, "reasons": reasons})
    return {"restaurant_id": restaurant_id, "dishes": dishes}


@mcp.tool(name="add_to_cart")
def add_to_cart_tool(ctx: Context, dish_id: str, quantity: int = 1) -> dict:
    """Add a dish. Refused with reasons if it breaks the diet, an allergen, or the one-restaurant rule."""
    uid = _user_id(ctx)
    if not 1 <= quantity <= 10:
        return {"ok": False, "status": 422, "detail": "quantity must be 1 to 10"}
    return _with_conn(cart.add_to_cart, uid, dish_id, quantity)


@mcp.tool()
def view_cart(ctx: Context) -> dict:
    """Current cart, total, and whether the total is over budget or needs reconfirmation."""
    uid = _user_id(ctx)
    with connect() as conn, conn.cursor() as cur:
        cur.execute(
            """SELECT c.dish_id, d.name, c.quantity, d.price, d.restaurant_id
               FROM cart_items c JOIN dishes d ON d.id = c.dish_id
               WHERE c.user_id = %s ORDER BY c.dish_id""",
            (uid,),
        )
        rows = cur.fetchall()
        cur.execute("SELECT budget FROM users WHERE id = %s", (uid,))
        budget = cur.fetchone()[0]
    total = sum(float(r[3]) * r[2] for r in rows)
    return {"items": [{"dish_id": r[0], "name": r[1], "quantity": r[2],
                       "price": float(r[3])} for r in rows],
            "restaurant_id": rows[0][4] if rows else None,
            "total": total, **cart_flags(total, budget)}


@mcp.tool(name="preview_order")
def preview_order_tool(ctx: Context) -> dict:
    """Check the cart against the profile and return a confirmation_id valid for 5 minutes. Required before place_order."""
    uid = _user_id(ctx)
    return _with_conn(orders.preview_order, uid)


@mcp.tool(name="place_order")
def place_order_tool(ctx: Context, confirmation_id: str, reconfirmed: bool = False) -> dict:
    """Place the order. Needs a valid, unused, unexpired confirmation_id from preview_order."""
    uid = _user_id(ctx)
    try:
        UUID(confirmation_id)
    except ValueError:
        return {"ok": False, "status": 422, "detail": "confirmation_id must be a UUID"}
    return _with_conn(orders.place_order, uid, confirmation_id, reconfirmed)


@mcp.tool()
def track_order(ctx: Context, order_id: int) -> dict:
    """Status and ETA of one of the user's orders."""
    uid = _user_id(ctx)
    with connect() as conn, conn.cursor() as cur:
        cur.execute("SELECT status, total, eta_at FROM orders WHERE id = %s AND user_id = %s",
                    (order_id, uid))
        row = cur.fetchone()
    if row is None:
        return {"ok": False, "status": 404, "detail": "order not found"}
    return {"ok": True, "result": {"order_id": order_id, "status": row[0],
                                   "total": float(row[1]), "eta_at": row[2].isoformat()}}


@mcp.tool()
def cancel_order(ctx: Context, order_id: int) -> dict:
    """Cancel an order, only while it is still PLACED (before the restaurant accepts it)."""
    uid = _user_id(ctx)
    with connect() as conn, conn.cursor() as cur:
        cur.execute(
            """UPDATE orders SET status = 'CANCELLED'
               WHERE id = %s AND user_id = %s AND status = 'PLACED'
               RETURNING id""",
            (order_id, uid),
        )
        if cur.fetchone() is None:
            return {"ok": False, "status": 409, "detail": "order not found or can no longer be cancelled"}
    return {"ok": True, "result": {"order_id": order_id, "status": "CANCELLED"}}