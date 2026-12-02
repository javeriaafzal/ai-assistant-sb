from alembic import op

revision = "0008"
down_revision = "0007"

SCOPE = """tenant = nullif(current_setting('assistant.tenant', true), '')
    AND session_id::text = nullif(current_setting('assistant.session', true), '')"""


def upgrade():
    op.execute("""CREATE TABLE stripe_test_attempts (
        tenant text NOT NULL, session_id uuid NOT NULL, id uuid PRIMARY KEY,
        quote_id uuid NOT NULL, pickup_slot_id uuid NOT NULL, idem uuid NOT NULL,
        snapshot jsonb NOT NULL, parameters jsonb NOT NULL, demand jsonb NOT NULL,
        expires_at timestamptz NOT NULL, provider_id text UNIQUE, checkout_url text,
        status text NOT NULL CHECK (status IN ('reserved', 'payment_pending', 'expired',
                       'confirmed_test', 'reconciliation_required')),
        receipt jsonb, created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
        UNIQUE (tenant, session_id, id),
        UNIQUE (tenant, session_id, quote_id), UNIQUE (tenant, session_id, idem),
        FOREIGN KEY (tenant, session_id, quote_id) REFERENCES checkout_quotes,
        FOREIGN KEY (tenant, pickup_slot_id) REFERENCES pickup_slots)""")
    op.execute("""CREATE TABLE stripe_test_events (
        tenant text NOT NULL, session_id uuid NOT NULL, id text PRIMARY KEY, attempt_id uuid NOT NULL,
        outcome text NOT NULL, received_at timestamptz NOT NULL DEFAULT clock_timestamp(),
        FOREIGN KEY (tenant, session_id, attempt_id) REFERENCES stripe_test_attempts (tenant, session_id, id))""")
    for name, grants in (("stripe_test_attempts", "SELECT, INSERT, UPDATE (provider_id, checkout_url, status, receipt)"),
                         ("stripe_test_events", "SELECT, INSERT")):
        op.execute(f"ALTER TABLE {name} ENABLE ROW LEVEL SECURITY")
        op.execute(f"CREATE POLICY stripe_scope ON {name} USING ({SCOPE}) WITH CHECK ({SCOPE})")
        op.execute(f"GRANT {grants} ON {name} TO assistant_runtime")
    op.execute("""CREATE FUNCTION public.stripe_test_scope(attempt uuid) RETURNS TABLE (tenant text, session_id uuid)
        LANGUAGE sql SECURITY DEFINER SET search_path = pg_catalog AS $$
        SELECT a.tenant, a.session_id FROM public.stripe_test_attempts a WHERE a.id = attempt $$""")
    op.execute("REVOKE ALL ON FUNCTION public.stripe_test_scope(uuid) FROM PUBLIC")
    op.execute("GRANT EXECUTE ON FUNCTION public.stripe_test_scope(uuid) TO assistant_runtime")


def downgrade():
    op.execute("DROP FUNCTION public.stripe_test_scope(uuid)")
    op.execute("DROP TABLE stripe_test_events")
    op.execute("DROP TABLE stripe_test_attempts")
