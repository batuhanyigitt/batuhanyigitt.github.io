-- 0009: who wrote a message, and the answer a person gave
ALTER TABLE tickets
    ADD COLUMN customer_name  TEXT NOT NULL DEFAULT '' CHECK (char_length(customer_name) <= 200),
    ADD COLUMN customer_email TEXT NOT NULL DEFAULT '' CHECK (char_length(customer_email) <= 254),
    ADD COLUMN reply          TEXT CHECK (char_length(reply) BETWEEN 1 AND 5000),
    ADD COLUMN replied_by     TEXT,
    ADD COLUMN replied_at     TIMESTAMPTZ,
    ADD COLUMN reply_sent     BOOLEAN NOT NULL DEFAULT false,
    ADD CONSTRAINT tickets_reply_is_whole CHECK ((reply IS NULL) = (replied_at IS NULL) AND (reply IS NULL) = (replied_by IS NULL));

CREATE INDEX tickets_waiting ON tickets (id DESC) WHERE replied_at IS NULL;
