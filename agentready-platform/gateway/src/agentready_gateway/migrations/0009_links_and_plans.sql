-- One-time links: an invitation, a new password, or a new account. Only the hash of the link is kept.
CREATE TABLE account_links (
    token_hash bytea PRIMARY KEY,
    kind text NOT NULL CHECK (kind IN ('invite', 'reset', 'signup')),
    user_id bigint REFERENCES users(id) ON DELETE CASCADE,
    details jsonb NOT NULL DEFAULT '{}',
    created_at timestamptz NOT NULL DEFAULT now(),
    expires_at timestamptz NOT NULL,
    used_at timestamptz,
    CHECK ((kind = 'signup') = (user_id IS NULL))
);
CREATE INDEX account_links_user ON account_links (user_id);
CREATE INDEX account_links_expires ON account_links (expires_at);

-- Attempts that count towards a limit, shared by every gateway process. The keys are hashed.
CREATE UNLOGGED TABLE attempts (
    name text NOT NULL,
    key_hash bytea NOT NULL,
    at timestamptz NOT NULL DEFAULT clock_timestamp()
);
CREATE INDEX attempts_key ON attempts (name, key_hash, at);

-- An organization without a plan was set up by the operator by hand and has no limits of its own.
ALTER TABLE organizations
    ADD COLUMN plan text CHECK (plan IN ('trial', 'starter', 'growth', 'agency')),
    ADD COLUMN plan_until timestamptz,
    ADD COLUMN stripe_customer text UNIQUE,
    ADD COLUMN stripe_subscription text UNIQUE,
    ADD COLUMN stripe_status text,  -- of that subscription; null for a plan paid by bank transfer
    ADD CHECK (plan IS NULL OR plan_until IS NOT NULL);
