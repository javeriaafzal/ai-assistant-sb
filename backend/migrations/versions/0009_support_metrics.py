from alembic import op

revision = "0009"
down_revision = "0008"

CUSTOMER = """tenant = nullif(current_setting('assistant.tenant', true), '')
    AND session_id::text = nullif(current_setting('assistant.session', true), '')"""
OWNER = """tenant = nullif(current_setting('assistant.tenant', true), '')
    AND EXISTS (SELECT 1 FROM business_memberships m WHERE m.tenant = {table}.tenant)"""


def upgrade():
    op.execute("""CREATE TABLE support_requests (
        tenant text NOT NULL, session_id uuid NOT NULL, id uuid NOT NULL,
        idem uuid NOT NULL, fingerprint text NOT NULL, reason text NOT NULL,
        summary text NOT NULL, contact text, status text NOT NULL DEFAULT 'open'
            CHECK (status IN ('open', 'in_progress', 'resolved')),
        created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
        PRIMARY KEY (tenant, session_id, id), UNIQUE (tenant, session_id, idem),
        FOREIGN KEY (tenant, session_id) REFERENCES conversations)""")
    op.execute("""CREATE TABLE captured_support_mail (
        tenant text NOT NULL, session_id uuid NOT NULL, request_id uuid NOT NULL,
        recipient text NOT NULL, subject text NOT NULL, body text NOT NULL,
        captured_at timestamptz NOT NULL DEFAULT clock_timestamp(),
        PRIMARY KEY (tenant, session_id, request_id),
        FOREIGN KEY (tenant, session_id, request_id) REFERENCES support_requests)""")
    op.execute("""CREATE TABLE customer_outcomes (
        tenant text NOT NULL, session_id uuid NOT NULL, outcome text NOT NULL
            CHECK (outcome IN ('resolved', 'unresolved')), updated_at timestamptz NOT NULL DEFAULT clock_timestamp(),
        PRIMARY KEY (tenant, session_id), FOREIGN KEY (tenant, session_id) REFERENCES conversations)""")
    op.execute("""CREATE TABLE simulated_checkout_starts (
        tenant text NOT NULL, session_id uuid NOT NULL, quote_id uuid NOT NULL,
        started_at timestamptz NOT NULL DEFAULT clock_timestamp(),
        PRIMARY KEY (tenant, session_id, quote_id),
        FOREIGN KEY (tenant, session_id, quote_id) REFERENCES checkout_quotes)""")
    for table in ("support_requests", "captured_support_mail", "customer_outcomes", "simulated_checkout_starts"):
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"CREATE POLICY customer_insert ON {table} FOR INSERT WITH CHECK ({CUSTOMER})")
        op.execute(f"CREATE POLICY customer_read ON {table} FOR SELECT USING ({CUSTOMER})")
        op.execute(f"CREATE POLICY owner_read ON {table} FOR SELECT USING ({OWNER.format(table=table)})")
        op.execute(f"GRANT SELECT, INSERT ON {table} TO assistant_runtime")
        op.execute(f"CREATE INDEX {table}_tenant ON {table} (tenant)")
    op.execute(f"CREATE POLICY owner_update ON support_requests FOR UPDATE USING ({OWNER.format(table='support_requests')})")
    op.execute("GRANT UPDATE (status) ON support_requests TO assistant_runtime")
    op.execute(f"CREATE POLICY customer_update ON customer_outcomes FOR UPDATE USING ({CUSTOMER})")
    op.execute("GRANT UPDATE (outcome, updated_at) ON customer_outcomes TO assistant_runtime")
    for table in ("agent_runs", "tool_executions", "conversations", "orders", "stripe_test_attempts"):
        scope = OWNER.format(table=table)
        op.execute(f"CREATE POLICY owner_metrics_read ON {table} FOR SELECT USING ({scope})")


def downgrade():
    for table in ("stripe_test_attempts", "orders", "conversations", "tool_executions", "agent_runs"):
        op.execute(f"DROP POLICY owner_metrics_read ON {table}")
    for table in ("simulated_checkout_starts", "customer_outcomes", "captured_support_mail", "support_requests"):
        op.execute(f"DROP TABLE {table}")
