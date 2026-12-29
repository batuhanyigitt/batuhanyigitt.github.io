-- An organization's own key for a hosted model. Encrypted with AI_KEY_SECRET, which is only in .env.
CREATE TABLE organization_ai (
    organization_id  bigint PRIMARY KEY REFERENCES organizations(id) ON DELETE CASCADE,
    provider         text NOT NULL CHECK (provider IN ('openai', 'anthropic')),
    key_encrypted    bytea NOT NULL,
    key_end          text NOT NULL CHECK (length(key_end) = 4),
    updated_at       timestamptz NOT NULL DEFAULT now()
);
