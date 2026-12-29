-- The profit an owner wants to reach in one calendar month, net grosz.
ALTER TABLE stores ADD COLUMN profit_goal bigint CHECK (profit_goal BETWEEN 1 AND 99999999999);

-- Costs that belong to no single order: ads, rent, software. Net grosz. A monthly cost counts every day of its month.
CREATE TABLE store_expenses (
    id          bigserial PRIMARY KEY,
    store_id    bigint NOT NULL REFERENCES stores(id) ON DELETE CASCADE,
    name        text NOT NULL CHECK (length(name) BETWEEN 1 AND 120),
    category    text NOT NULL CHECK (category IN ('ads', 'software', 'rent', 'people', 'other')),
    amount      bigint NOT NULL CHECK (amount BETWEEN 1 AND 9999999999),
    monthly     boolean NOT NULL,
    starts      date NOT NULL,
    ends        date,
    created_at  timestamptz NOT NULL DEFAULT now(),
    CHECK (ends IS NULL OR ends >= starts)
);
CREATE INDEX store_expenses_by_store ON store_expenses (store_id, starts DESC);

-- A discount the shop really ran. The result is kept, because orders are deleted after 90 days.
CREATE TABLE store_campaigns (
    id          bigserial PRIMARY KEY,
    store_id    bigint NOT NULL REFERENCES stores(id) ON DELETE CASCADE,
    name        text NOT NULL CHECK (length(name) BETWEEN 1 AND 120),
    kind        text NOT NULL CHECK (kind IN ('percent', 'fixed', 'free_shipping', 'other')),
    value       integer NOT NULL DEFAULT 0 CHECK (value BETWEEN 0 AND 99999999),
    ad_spend    bigint NOT NULL DEFAULT 0 CHECK (ad_spend BETWEEN 0 AND 9999999999),
    starts      date NOT NULL,
    ends        date NOT NULL,
    result      jsonb,
    created_at  timestamptz NOT NULL DEFAULT now(),
    CHECK (ends BETWEEN starts AND starts + 44)
);
CREATE INDEX store_campaigns_by_store ON store_campaigns (store_id, starts DESC);
