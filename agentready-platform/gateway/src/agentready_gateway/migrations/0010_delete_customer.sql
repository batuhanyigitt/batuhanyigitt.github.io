-- The history is append-only and keeps its numbers when a customer or a person is deleted, as it does for a test shop.
ALTER TABLE audit_events DROP CONSTRAINT audit_events_organization_id_fkey;
ALTER TABLE audit_events DROP CONSTRAINT audit_events_user_id_fkey;
