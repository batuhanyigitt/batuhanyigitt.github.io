-- Products an owner thinks about selling. Only what was typed is stored: the result is calculated again each time.
CREATE TABLE store_ideas (
    id          bigserial PRIMARY KEY,
    store_id    bigint NOT NULL REFERENCES stores(id) ON DELETE CASCADE,
    idea        jsonb NOT NULL,
    created_at  timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX store_ideas_by_store ON store_ideas (store_id, id DESC);
