-- Organizations own stores; people join an organization with one role.
-- Every module call goes through a store, so a store is the unit of isolation.

CREATE TABLE organizations (
    id          bigserial PRIMARY KEY,
    name        text NOT NULL CHECK (length(name) BETWEEN 1 AND 200),
    created_at  timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE stores (
    id               bigserial PRIMARY KEY,
    organization_id  bigint NOT NULL REFERENCES organizations(id) ON DELETE RESTRICT,
    name             text NOT NULL CHECK (length(name) BETWEEN 1 AND 200),
    currency         char(3) NOT NULL CHECK (currency ~ '^[A-Z]{3}$'),
    -- Public storefront host for readiness checks, lowercase, no scheme. Empty until the owner sets it.
    domain           text CHECK (domain IS NULL OR domain ~ '^([a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}$'),
    -- Written permission to read the storefront, recorded by an owner.
    readiness_authorized_by    text,
    readiness_authorized_at    timestamptz,
    -- Which CommerceFlow deployment holds this store's orders and tickets (NULL: not connected).
    commerceflow_instance      text,
    -- The KnowledgeCore tenant with this store's documents (NULL: not connected).
    knowledge_tenant           text CHECK (knowledge_tenant IS NULL OR knowledge_tenant ~ '^[a-z][a-z0-9-]{0,63}$'),
    created_at       timestamptz NOT NULL DEFAULT now(),
    CHECK ((readiness_authorized_by IS NULL) = (readiness_authorized_at IS NULL))
);
-- One backend tenant belongs to exactly one store: a second store can never read the first one's data.
CREATE UNIQUE INDEX stores_one_commerceflow_instance ON stores (commerceflow_instance)
    WHERE commerceflow_instance IS NOT NULL;
CREATE UNIQUE INDEX stores_one_knowledge_tenant ON stores (knowledge_tenant) WHERE knowledge_tenant IS NOT NULL;

CREATE TABLE users (
    id             bigserial PRIMARY KEY,
    email          text NOT NULL UNIQUE CHECK (email = lower(email) AND email ~ '^[^@\s]+@[^@\s]+\.[^@\s]+$'),
    name           text NOT NULL CHECK (length(name) BETWEEN 1 AND 200),
    password_hash  text NOT NULL,
    disabled_at    timestamptz,
    created_at     timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE memberships (
    user_id          bigint NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    organization_id  bigint NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
    role             text NOT NULL CHECK (role IN ('owner', 'operator', 'support_agent')),
    created_at       timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (user_id, organization_id)
);

-- Only a SHA-256 of the session token is stored: a database dump cannot be replayed as a sign-in.
CREATE TABLE sessions (
    token_hash   bytea PRIMARY KEY CHECK (length(token_hash) = 32),
    user_id      bigint NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    created_at   timestamptz NOT NULL DEFAULT now(),
    expires_at   timestamptz NOT NULL,
    revoked_at   timestamptz
);
CREATE INDEX sessions_by_user ON sessions (user_id);

CREATE TABLE readiness_reports (
    id          bigserial PRIMARY KEY,
    store_id    bigint NOT NULL REFERENCES stores(id) ON DELETE CASCADE,
    host        text NOT NULL,
    checks      jsonb NOT NULL,
    html        text NOT NULL,
    sample      boolean NOT NULL DEFAULT false,   -- synthetic example, not a scan of a real store
    created_by  bigint REFERENCES users(id) ON DELETE SET NULL,
    created_at  timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX readiness_reports_by_store ON readiness_reports (store_id, id DESC);

CREATE TABLE audit_events (
    id               bigserial PRIMARY KEY,
    at               timestamptz NOT NULL DEFAULT now(),
    organization_id  bigint REFERENCES organizations(id) ON DELETE SET NULL,
    store_id         bigint REFERENCES stores(id) ON DELETE SET NULL,
    user_id          bigint REFERENCES users(id) ON DELETE SET NULL,
    action           text NOT NULL,
    details          jsonb NOT NULL DEFAULT '{}'::jsonb
);
CREATE INDEX audit_events_by_store ON audit_events (store_id, id DESC);

-- History is append-only, whoever asks.
CREATE FUNCTION audit_events_append_only() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION 'audit_events is append-only';
END $$;
CREATE TRIGGER audit_events_no_update BEFORE UPDATE OR DELETE ON audit_events
    FOR EACH ROW EXECUTE FUNCTION audit_events_append_only();
CREATE TRIGGER audit_events_no_truncate BEFORE TRUNCATE ON audit_events
    FOR EACH STATEMENT EXECUTE FUNCTION audit_events_append_only();
