-- Any provider with a key, not only OpenAI and Anthropic. An empty model means the default of the provider.
ALTER TABLE organization_ai DROP CONSTRAINT organization_ai_provider_check;
ALTER TABLE organization_ai ADD CONSTRAINT organization_ai_provider_check CHECK (provider ~ '^[a-z]{2,20}$');
ALTER TABLE organization_ai ADD COLUMN model text NOT NULL DEFAULT '' CHECK (length(model) <= 200);
ALTER TABLE organization_ai ADD COLUMN base_url text NOT NULL DEFAULT '' CHECK (length(base_url) <= 500);
ALTER TABLE organization_ai ADD COLUMN json_mode text NOT NULL DEFAULT 'schema'
    CHECK (json_mode IN ('schema', 'schema_only', 'object', 'text'));
