-- One write key per store for the WordPress connector. Only a SHA-256 is stored, as with sessions.
CREATE TABLE connector_keys (
    store_id      bigint PRIMARY KEY REFERENCES stores(id) ON DELETE CASCADE,
    key_hash      bytea NOT NULL UNIQUE CHECK (length(key_hash) = 32),
    created_by    bigint NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    created_at    timestamptz NOT NULL DEFAULT now(),
    last_used_at  timestamptz
);

-- Sales lines without customer data. The gateway rejects unknown fields before they reach this table.
CREATE TABLE store_orders (
    store_id      bigint NOT NULL REFERENCES stores(id) ON DELETE CASCADE,
    order_id      text NOT NULL CHECK (order_id ~ '^[A-Za-z0-9_-]{1,40}$'),
    occurred_at   timestamptz NOT NULL,
    payload       jsonb NOT NULL,
    received_at   timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (store_id, order_id)
);
CREATE INDEX store_orders_by_date ON store_orders (store_id, occurred_at DESC);
