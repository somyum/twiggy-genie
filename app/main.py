from contextlib import asynccontextmanager
from uuid import UUID, uuid4

import jwt
from fastapi import Depends, FastAPI, Header, HTTPException
from pydantic import BaseModel, Field

from app import cart, orders
from app.auth import issue_token, user_id_from_token
from app.db import connect
from app.mcp_server import mcp


@asynccontextmanager
async def lifespan(_app: FastAPI):
    # Mounted sub-apps don't run their own lifespan, so start the MCP session manager here.
    async with mcp.session_manager.run():
        yield


app = FastAPI(title="Twiggy Genie", lifespan=lifespan)
app.mount("/mcp", mcp.streamable_http_app())


class EvalProfile(BaseModel):
    diet: str = Field(pattern="^(veg|jain|eggetarian|nonveg)$")
    allergens: list[str] = []
    city: str
    budget: int = Field(default=500, gt=0)


class AddToCartRequest(BaseModel):
    dish_id: str
    quantity: int = Field(default=1, gt=0, le=10)


class PlaceOrderRequest(BaseModel):
    confirmation_id: UUID
    reconfirmed: bool = False


@app.post("/api/eval/token")
def eval_token(profile: EvalProfile):
    with connect() as conn, conn.cursor() as cur:
        cur.execute(
            """INSERT INTO users (email, password_hash, name, address,
                                  diet, allergens, budget)
               VALUES (%s, 'eval', 'eval', %s, %s, %s, %s)
               RETURNING id""",
            (f"eval-{uuid4()}@eval.local", profile.city,
             profile.diet, profile.allergens, profile.budget),
        )
        user_id = cur.fetchone()[0]
    return {"token": issue_token(user_id)}


def current_user(authorization: str = Header(...)) -> int:
    token = authorization.removeprefix("Bearer ").strip()
    try:
        return user_id_from_token(token)
    except jwt.PyJWTError:
        raise HTTPException(401, "invalid token")


@app.post("/api/cart/items")
def cart_add(body: AddToCartRequest, user_id: int = Depends(current_user)):
    with connect() as conn:
        return cart.add_to_cart(conn, user_id, body.dish_id, body.quantity)


@app.post("/api/orders/preview")
def orders_preview(user_id: int = Depends(current_user)):
    with connect() as conn:
        return orders.preview_order(conn, user_id)


@app.post("/api/orders")
def orders_place(body: PlaceOrderRequest, user_id: int = Depends(current_user)):
    with connect() as conn:
        return orders.place_order(conn, user_id, str(body.confirmation_id), body.reconfirmed)