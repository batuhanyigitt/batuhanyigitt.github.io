-- The orders an owner uploads for the calculators, and what the owner typed in the store simulation.
-- A file has no customer in it: the panel turns buyers into numbers before it sends the rows.
CREATE TABLE store_numbers (
    store_id    bigint PRIMARY KEY REFERENCES stores(id) ON DELETE CASCADE,
    file        jsonb,
    simulation  jsonb,
    updated_at  timestamptz NOT NULL DEFAULT now()
);
