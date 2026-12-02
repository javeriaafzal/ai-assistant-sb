from alembic import op

revision = "0007"
down_revision = "0006"


def upgrade():
    op.execute("""CREATE TABLE shopify_test_carts (
        tenant text NOT NULL, session_id uuid NOT NULL, id uuid NOT NULL,
        fingerprint text NOT NULL, result jsonb,
        PRIMARY KEY (tenant, session_id, id),
        FOREIGN KEY (tenant, session_id) REFERENCES conversations (tenant, id))""")
    op.execute("ALTER TABLE shopify_test_carts ENABLE ROW LEVEL SECURITY")
    op.execute("""CREATE POLICY external_cart_scope ON shopify_test_carts USING (
        tenant = nullif(current_setting('assistant.tenant', true), '') AND
        session_id::text = nullif(current_setting('assistant.session', true), ''))""")
    op.execute("GRANT SELECT, INSERT, UPDATE (result) ON shopify_test_carts TO assistant_runtime")


def downgrade():
    op.execute("DROP TABLE shopify_test_carts")
