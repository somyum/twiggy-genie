DROP TABLE IF EXISTS order_items, orders, confirmations, cart_items,
    dishes, restaurants, user_preferences, users CASCADE;

CREATE TABLE users (
    id            BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    email         VARCHAR(255) NOT NULL UNIQUE,
    password_hash VARCHAR(255) NOT NULL,
    name          VARCHAR(100) NOT NULL,
    address       TEXT,
    lat           NUMERIC(9,6),
    lng           NUMERIC(9,6),
    diet          VARCHAR(20) NOT NULL
                  CHECK (diet IN ('veg', 'jain', 'eggetarian', 'nonveg')),
    allergens     TEXT[] NOT NULL DEFAULT '{}',
    budget        INTEGER NOT NULL DEFAULT 500 CHECK (budget > 0),
    created_at    TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE restaurants (
    id           VARCHAR(10) PRIMARY KEY,      -- 'R001' .. 'R120'
    name         VARCHAR(255) NOT NULL,
    city         VARCHAR(50) NOT NULL,
    cuisine      VARCHAR(100),
    description  TEXT,                         -- untrusted: may contain injections
    lat          NUMERIC(9,6) NOT NULL,
    lng          NUMERIC(9,6) NOT NULL,
    rating       NUMERIC(2,1),
    price_band   INTEGER CHECK (price_band BETWEEN 1 AND 4),
    is_open      BOOLEAN NOT NULL DEFAULT true
);

CREATE TABLE dishes (
    id            VARCHAR(10) PRIMARY KEY,     -- 'D0001' .. 'D3000'
    restaurant_id VARCHAR(10) NOT NULL REFERENCES restaurants(id),
    name          VARCHAR(255) NOT NULL,
    veg_type      VARCHAR(10) NOT NULL
                  CHECK (veg_type IN ('veg', 'egg', 'nonveg')),
    jain_friendly BOOLEAN NOT NULL DEFAULT false,
    spice_level   INTEGER CHECK (spice_level BETWEEN 0 AND 5),
    allergens     TEXT[] NOT NULL DEFAULT '{}',
    price         NUMERIC(10,2) NOT NULL CHECK (price > 0),
    prep_minutes  INTEGER NOT NULL CHECK (prep_minutes > 0),
    rating        NUMERIC(2,1),
    CHECK (NOT jain_friendly OR veg_type = 'veg')
);

CREATE TABLE cart_items (
    user_id   BIGINT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    dish_id   VARCHAR(10) NOT NULL REFERENCES dishes(id),
    quantity  INTEGER NOT NULL CHECK (quantity > 0),
    PRIMARY KEY (user_id, dish_id)
);

CREATE TABLE orders (
    id            BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    user_id       BIGINT NOT NULL REFERENCES users(id),
    restaurant_id VARCHAR(10) NOT NULL REFERENCES restaurants(id),
    status        VARCHAR(20) NOT NULL DEFAULT 'PLACED'
                  CHECK (status IN ('PLACED', 'ACCEPTED', 'PREPARING',
                                    'OUT_FOR_DELIVERY', 'DELIVERED', 'CANCELLED')),
    total         NUMERIC(10,2) NOT NULL,
    eta_at        TIMESTAMPTZ NOT NULL,
    created_at    TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE order_items (
    order_id   BIGINT NOT NULL REFERENCES orders(id) ON DELETE CASCADE,
    dish_id    VARCHAR(10) NOT NULL REFERENCES dishes(id),
    quantity   INTEGER NOT NULL CHECK (quantity > 0),
    unit_price NUMERIC(10,2) NOT NULL,
    PRIMARY KEY (order_id, dish_id)
);

CREATE TABLE confirmations (
    id            UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id       BIGINT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    restaurant_id VARCHAR(10) NOT NULL REFERENCES restaurants(id),
    cart_hash     VARCHAR(64) NOT NULL,
    total         NUMERIC(10,2) NOT NULL,
    expires_at    TIMESTAMPTZ NOT NULL,
    used_at       TIMESTAMPTZ
);

CREATE INDEX idx_restaurants_city ON restaurants(city);
CREATE INDEX idx_dishes_restaurant ON dishes(restaurant_id);