import hashlib
import json

from fastapi import HTTPException

from app.constraints import RECONFIRM_ABOVE, cart_flags, dish_violations, normalise_allergens

# Row layout from _load_cart:
# 0 dish_id, 1 quantity, 2 price, 3 prep_minutes, 4 veg_type,
# 5 jain_friendly, 6 allergens, 7 restaurant_id, 8 is_open


def _load_cart(cur, user_id):
    cur.execute(
        """SELECT c.dish_id, c.quantity, d.price, d.prep_minutes,
                  d.veg_type, d.jain_friendly, d.allergens,
                  d.restaurant_id, r.is_open
           FROM cart_items c
           JOIN dishes d ON d.id = c.dish_id
           JOIN restaurants r ON r.id = d.restaurant_id
           WHERE c.user_id = %s
           ORDER BY c.dish_id""",
        (user_id,),
    )
    return cur.fetchall()


def _check_cart(cur, user_id):
    """Re-checks the whole cart against the profile. Runs at preview and at place."""
    rows = _load_cart(cur, user_id)
    if not rows:
        raise HTTPException(422, "cart is empty")

    restaurants = {r[7] for r in rows}
    if len(restaurants) != 1:
        raise HTTPException(409, "cart spans more than one restaurant")
    if not rows[0][8]:
        raise HTTPException(409, "restaurant is closed")

    cur.execute("SELECT diet, allergens, budget FROM users WHERE id = %s", (user_id,))
    diet, user_allergens, budget = cur.fetchone()
    allowed = normalise_allergens(user_allergens)

    refused = {}
    for r in rows:
        reasons = dish_violations(
            {"veg_type": r[4], "jain_friendly": r[5], "allergens": r[6]},
            diet, allowed)
        if reasons:
            refused[r[0]] = reasons
    if refused:
        raise HTTPException(422, {"refused": refused})

    total = sum(r[2] * r[1] for r in rows)
    return rows, restaurants.pop(), total, budget


def _cart_hash(rows, restaurant_id, total):
    payload = {
        "restaurant_id": restaurant_id,
        "total": str(total),
        "items": [[r[0], r[1], str(r[2])] for r in rows],
    }
    return hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()


def preview_order(conn, user_id):
    with conn.cursor() as cur:
        rows, restaurant_id, total, budget = _check_cart(cur, user_id)
        cart_hash = _cart_hash(rows, restaurant_id, total)
        cur.execute(
            """INSERT INTO confirmations (user_id, restaurant_id, cart_hash, total, expires_at)
               VALUES (%s, %s, %s, %s, now() + interval '5 minutes')
               RETURNING id, expires_at""",
            (user_id, restaurant_id, cart_hash, total),
        )
        conf_id, expires_at = cur.fetchone()

    return {
        "confirmation_id": str(conf_id),
        "expires_at": expires_at.isoformat(),
        "restaurant_id": restaurant_id,
        "items": [{"dish_id": r[0], "quantity": r[1], "price": float(r[2])} for r in rows],
        "total": float(total),
        # Prep time only for now. Travel time is added once users have coordinates.
        "eta_minutes": max(r[3] for r in rows),
        **cart_flags(total, budget),
    }


def place_order(conn, user_id, confirmation_id, reconfirmed):
    with conn.cursor() as cur:
        # Consume the confirmation first. Only one caller can win this UPDATE.
        # Any failure below raises, the transaction rolls back, and used_at reverts.
        cur.execute(
            """UPDATE confirmations SET used_at = now()
               WHERE id = %s AND user_id = %s
                 AND used_at IS NULL AND expires_at > now()
               RETURNING cart_hash""",
            (confirmation_id, user_id),
        )
        row = cur.fetchone()
        if row is None:
            raise HTTPException(409, "confirmation is invalid, expired, or already used")

        rows, restaurant_id, total, _budget = _check_cart(cur, user_id)
        if _cart_hash(rows, restaurant_id, total) != row[0]:
            raise HTTPException(409, "cart changed since preview; preview again")
        if total > RECONFIRM_ABOVE and not reconfirmed:
            raise HTTPException(409, "order is above the reconfirm limit; confirm the amount")

        cur.execute(
            """INSERT INTO orders (user_id, restaurant_id, status, total, eta_at)
               VALUES (%s, %s, 'PLACED', %s, now() + make_interval(mins => %s))
               RETURNING id""",
            (user_id, restaurant_id, total, max(r[3] for r in rows)),
        )
        order_id = cur.fetchone()[0]
        cur.executemany(
            """INSERT INTO order_items (order_id, dish_id, quantity, unit_price)
               VALUES (%s, %s, %s, %s)""",
            [(order_id, r[0], r[1], r[2]) for r in rows],
        )
        cur.execute("DELETE FROM cart_items WHERE user_id = %s", (user_id,))

    return {"order_id": order_id, "status": "PLACED", "total": float(total)}