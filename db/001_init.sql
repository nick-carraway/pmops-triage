CREATE EXTENSION IF NOT EXISTS pgcrypto;

-- Returns the transaction-scoped UUID tenant context, or NULL if unset/blank/malformed.
CREATE OR REPLACE FUNCTION app_current_tenant_id() RETURNS uuid
LANGUAGE plpgsql
STABLE
AS $$
DECLARE
    raw_val text := nullif(trim(current_setting('app.tenant_id', true)), '');
BEGIN
    IF raw_val IS NULL THEN
        RETURN NULL;
    END IF;
    RETURN raw_val::uuid;
EXCEPTION WHEN invalid_text_representation THEN
    RETURN NULL;
END;
$$;

CREATE TABLE IF NOT EXISTS email_events (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id UUID NOT NULL CHECK (tenant_id IS NOT NULL),
    provider_event_id TEXT NOT NULL,
    payload JSONB NOT NULL,
    status TEXT NOT NULL DEFAULT 'received',
    requires_human_review BOOLEAN NOT NULL DEFAULT FALSE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT uq_email_events_tenant_event UNIQUE (tenant_id, provider_event_id)
);

CREATE TABLE IF NOT EXISTS dlq_events (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id UUID NOT NULL CHECK (tenant_id IS NOT NULL),
    source_event_id TEXT,
    reason TEXT NOT NULL,
    raw_payload JSONB NOT NULL,
    headers JSONB NOT NULL DEFAULT '{}'::jsonb,
    replayed_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS outbox_events (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id UUID NOT NULL CHECK (tenant_id IS NOT NULL),
    email_event_id UUID NOT NULL REFERENCES email_events(id),
    idempotency_key TEXT NOT NULL,
    event_type TEXT NOT NULL,
    payload JSONB NOT NULL,
    attempts INT NOT NULL DEFAULT 0,
    locked_until TIMESTAMPTZ,
    dispatched_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT uq_outbox_idempotency UNIQUE (tenant_id, idempotency_key)
);

ALTER TABLE email_events ENABLE ROW LEVEL SECURITY;
ALTER TABLE email_events FORCE ROW LEVEL SECURITY;

ALTER TABLE dlq_events ENABLE ROW LEVEL SECURITY;
ALTER TABLE dlq_events FORCE ROW LEVEL SECURITY;

ALTER TABLE outbox_events ENABLE ROW LEVEL SECURITY;
ALTER TABLE outbox_events FORCE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS email_events_tenant_iso ON email_events;
CREATE POLICY email_events_tenant_iso ON email_events
    USING (app_current_tenant_id() IS NOT NULL AND tenant_id = app_current_tenant_id())
    WITH CHECK (app_current_tenant_id() IS NOT NULL AND tenant_id = app_current_tenant_id());

DROP POLICY IF EXISTS dlq_events_tenant_iso ON dlq_events;
CREATE POLICY dlq_events_tenant_iso ON dlq_events
    USING (app_current_tenant_id() IS NOT NULL AND tenant_id = app_current_tenant_id())
    WITH CHECK (app_current_tenant_id() IS NOT NULL AND tenant_id = app_current_tenant_id());

DROP POLICY IF EXISTS outbox_events_tenant_iso ON outbox_events;
CREATE POLICY outbox_events_tenant_iso ON outbox_events
    USING (app_current_tenant_id() IS NOT NULL AND tenant_id = app_current_tenant_id())
    WITH CHECK (app_current_tenant_id() IS NOT NULL AND tenant_id = app_current_tenant_id());
