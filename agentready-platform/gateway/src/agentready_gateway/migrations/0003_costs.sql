-- What a store pays for its products. A new cost starts on the day it is entered, so earlier profit stays as it was.
CREATE TABLE product_costs (
    store_id    bigint NOT NULL REFERENCES stores(id) ON DELETE CASCADE,
    sku         text NOT NULL CHECK (sku ~ '^[A-Za-z0-9_-]{1,40}$'),
    valid_from  timestamptz NOT NULL,
    unit_cost   bigint NOT NULL CHECK (unit_cost BETWEEN 1 AND 9999999999),
    label       text NOT NULL DEFAULT '' CHECK (length(label) <= 120),
    updated_by  bigint REFERENCES users(id) ON DELETE SET NULL,
    updated_at  timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (store_id, sku, valid_from)
);

-- Costs per order that WooCommerce does not know. Integer grosz, payment fee in basis points of the paid total.
CREATE TABLE order_costs (
    store_id     bigint PRIMARY KEY REFERENCES stores(id) ON DELETE CASCADE,
    carrier      bigint NOT NULL CHECK (carrier BETWEEN 0 AND 9999999999),
    packaging    bigint NOT NULL CHECK (packaging BETWEEN 0 AND 9999999999),
    payment_bps  integer NOT NULL CHECK (payment_bps BETWEEN 0 AND 10000)
);
