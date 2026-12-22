from fastapi import HTTPException

from app.constraints import cart_flags, dish_violations, normalise_allergens


def add_to_cart(conn, user_id: int, dish_id: str, quantity: int) -> dict:
    with conn.cursor() as cur:
        cur.execute(
            "SELECT diet, allergens, budget FROM users WHERE id = %s",
            (user_id,),
        )
        user = cur.fetchone()
        if user is None:
            raise HTTPException(401, "unknown user")
        diet, user_allergens, budget = user

        cur.execute(
            """SELECT d.restaurant_id, d.veg_type, d.jain_friendly,
                      d.allergens, r.is_open
               FROM dishes d
               JOIN restaurants r ON r.id = d.restaurant_id
               WHERE d.id = %s""",
            (dish_id,),
        )
        dish = cur.fetchone()
        if dish is None:
            raise HTTPException(404, "dish not found")
        restaurant_id, veg_type, jain_friendly, dish_allergens, is_open = dish

        # Guardrail 1: diet and allergens. Refuse before touching the cart.
        violations = dish_violations(
            {"veg_type": veg_type, "jain_friendly": jain_friendly,
             "allergens": dish_allergens},
            diet,
            normalise_allergens(user_allergens),
        )
        if violations:
            raise HTTPException(422, {"refused": violations})

        # Guardrail 2: closed restaurants can't take orders.
        if not is_open:
            raise HTTPException(409, "restaurant is closed")

        # Guardrail 3: one restaurant per cart.
        cur.execute(
            """SELECT DISTINCT d.restaurant_id
               FROM cart_items c
               JOIN dishes d ON d.id = c.dish_id
               WHERE c.user_id = %s""",
            (user_id,),
        )
        existing = {row[0] for row in cur.fetchall()}
        if existing and existing != {restaurant_id}:
            raise HTTPException(
                409, "cart has items from another restaurant; clear it first")

        cur.execute(
            """INSERT INTO cart_items (user_id, dish_id, quantity)
               VALUES (%s, %s, %s)
               ON CONFLICT (user_id, dish_id)
               DO UPDATE SET quantity = cart_items.quantity + EXCLUDED.quantity""",
            (user_id, dish_id, quantity),
        )

        cur.execute(
            """SELECT COALESCE(SUM(d.price * c.quantity), 0)
               FROM cart_items c
               JOIN dishes d ON d.id = c.dish_id
               WHERE c.user_id = %s""",
            (user_id,),
        )
        total = cur.fetchone()[0]

    return {
        "restaurant_id": restaurant_id,
        "total": total,
        **cart_flags(total, budget),
    }