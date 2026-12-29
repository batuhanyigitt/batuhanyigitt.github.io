-- A test shop has invented products and orders. It never receives data from WooCommerce.
ALTER TABLE stores ADD COLUMN kind text NOT NULL DEFAULT 'woocommerce' CHECK (kind IN ('woocommerce', 'test'));

-- A test shop can be deleted. The append-only history keeps its number: clearing it would change old entries.
ALTER TABLE audit_events DROP CONSTRAINT audit_events_store_id_fkey;

-- Prices are gross grosz, as a Polish shop shows them. Cost is net. NULL cost: unknown. NULL stock: not tracked.
CREATE TABLE test_products (
    store_id    bigint NOT NULL REFERENCES stores(id) ON DELETE CASCADE,
    sku         text NOT NULL CHECK (sku ~ '^[A-Za-z0-9_-]{1,40}$'),
    name        text NOT NULL CHECK (length(name) BETWEEN 1 AND 120),
    price       bigint NOT NULL CHECK (price BETWEEN 1 AND 99999999),
    cost        bigint CHECK (cost BETWEEN 1 AND 99999999),
    stock       integer CHECK (stock BETWEEN 0 AND 1000000),
    lowest      bigint CHECK (lowest BETWEEN 1 AND 99999999),
    created_at  timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (store_id, sku)
);

-- What the shop promises its customers, typed by the owner. Reply drafts use it next to the shop's documents.
CREATE TABLE store_rules (
    store_id    bigint PRIMARY KEY REFERENCES stores(id) ON DELETE CASCADE,
    body        text NOT NULL CHECK (length(body) <= 20000),
    updated_at  timestamptz NOT NULL DEFAULT now()
);

-- Calls to the hosted model, per month. Numbers only: no question, answer or name is kept.
CREATE TABLE ai_usage (
    month          date NOT NULL,
    store_id       bigint NOT NULL REFERENCES stores(id) ON DELETE CASCADE,
    purpose        text NOT NULL CHECK (purpose ~ '^[a-z_]{1,40}$'),
    calls          integer NOT NULL DEFAULT 0,
    failed         integer NOT NULL DEFAULT 0,
    input_tokens   bigint NOT NULL DEFAULT 0,
    output_tokens  bigint NOT NULL DEFAULT 0,
    PRIMARY KEY (month, store_id, purpose)
);
