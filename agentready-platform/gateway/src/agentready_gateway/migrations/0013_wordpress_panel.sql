-- "Open the panel" in WordPress. The plugin asks for a link that works once and for one minute.
CREATE TABLE panel_links (
    token_hash  bytea PRIMARY KEY,
    store_id    bigint NOT NULL REFERENCES stores(id) ON DELETE CASCADE,
    wp_user     bigint NOT NULL,
    wp_name     text NOT NULL CHECK (length(wp_name) <= 120),
    expires_at  timestamptz NOT NULL
);
CREATE INDEX panel_links_expires ON panel_links (expires_at);

-- Who may open the panel from WordPress without a password: a person who signed in once and agreed to it.
CREATE TABLE panel_openers (
    store_id    bigint NOT NULL REFERENCES stores(id) ON DELETE CASCADE,
    wp_user     bigint NOT NULL,
    wp_name     text NOT NULL,
    user_id     bigint NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    created_at  timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (store_id, wp_user)
);
CREATE INDEX panel_openers_user ON panel_openers (user_id);
