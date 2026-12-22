from uuid import uuid4

from fastapi import FastAPI
from pydantic import BaseModel, Field

from app.auth import issue_token
from app.db import connect

app = FastAPI(title="Twiggy Genie")


class EvalProfile(BaseModel):
    diet: str = Field(pattern="^(veg|jain|eggetarian|nonveg)$")
    allergens: list[str] = []
    city: str
    budget: int = Field(default=500, gt=0)


@app.post("/api/eval/token")
def eval_token(profile: EvalProfile):
    # Eval users get a throwaway email and no real password.
    # Real signup and login come later with proper hashing.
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