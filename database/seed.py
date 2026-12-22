"""Load the Twiggy dataset into Postgres.

Run from the repo root: python database/seed.py
Needs DATABASE_URL in .env, e.g. postgresql://postgres:<password>@localhost:5432/twiggy_genie
"""
import json
import os
from pathlib import Path

import psycopg
from dotenv import load_dotenv

load_dotenv()
DATA_DIR = Path(__file__).resolve().parent.parent / "data"

RESTAURANT_SQL = """
    INSERT INTO restaurants
        (id, name, city, cuisine, description, lat, lng, rating, price_band, is_open)
    VALUES
        (%(id)s, %(name)s, %(city)s, %(cuisine)s, %(description)s,
         %(lat)s, %(lng)s, %(rating)s, %(price_band)s, %(is_open)s)
    ON CONFLICT (id) DO NOTHING
"""

DISH_SQL = """
    INSERT INTO dishes
        (id, restaurant_id, name, veg_type, jain_friendly, spice_level,
         allergens, price, prep_minutes, rating)
    VALUES
        (%(id)s, %(restaurant_id)s, %(name)s, %(veg_type)s, %(jain_friendly)s,
         %(spice_level)s, %(allergens)s, %(price)s, %(prep_minutes)s, %(rating)s)
    ON CONFLICT (id) DO NOTHING
"""


def load_json(name):
    with open(DATA_DIR / name, encoding="utf-8") as f:
        return json.load(f)


def main():
    restaurants = load_json("restaurants.json")
    dishes = load_json("dishes.json")

    # One transaction: commits only if every row inserts, otherwise rolls back.
    with psycopg.connect(os.environ["DATABASE_URL"]) as conn:
        with conn.cursor() as cur:
            cur.executemany(RESTAURANT_SQL, restaurants)
            cur.executemany(DISH_SQL, dishes)

            cur.execute("SELECT count(*) FROM restaurants")
            n_restaurants = cur.fetchone()[0]
            cur.execute("SELECT count(*) FROM dishes")
            n_dishes = cur.fetchone()[0]

    print(f"restaurants: {n_restaurants} (expected 120)")
    print(f"dishes: {n_dishes} (expected 3000)")


if __name__ == "__main__":
    main()