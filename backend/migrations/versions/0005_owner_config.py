from alembic import op

revision = "0005"
down_revision = "0004"


def upgrade():
    op.execute("ALTER TABLE businesses ADD COLUMN widget_settings jsonb NOT NULL DEFAULT '{}'::jsonb")
    op.execute("""CREATE TABLE business_drafts (
        tenant text PRIMARY KEY REFERENCES businesses(public_id),
        version bigint NOT NULL CHECK (version > 0),
        data jsonb NOT NULL)""")
    op.execute("""CREATE TABLE business_publications (
        tenant text NOT NULL REFERENCES businesses(public_id),
        id uuid NOT NULL, created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
        data jsonb NOT NULL, PRIMARY KEY (tenant, id))""")
    for table, permissions in (("business_drafts", "SELECT, INSERT, UPDATE"),
                               ("business_publications", "SELECT, INSERT")):
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"""CREATE POLICY tenant_owner ON {table} USING (
          tenant = nullif(current_setting('assistant.tenant', true), '') AND
          EXISTS (SELECT 1 FROM business_memberships m WHERE m.tenant = {table}.tenant))""")
        op.execute(f"GRANT {permissions} ON {table} TO assistant_runtime")
    op.execute("""CREATE POLICY owner_update_business ON businesses FOR UPDATE USING (
        public_id = nullif(current_setting('assistant.tenant', true), '') AND
        EXISTS (SELECT 1 FROM business_memberships m WHERE m.tenant = public_id))""")
    op.execute("GRANT UPDATE (configuration, published, widget_settings) ON businesses TO assistant_runtime")


def downgrade():
    op.execute("REVOKE UPDATE (configuration, published, widget_settings) ON businesses FROM assistant_runtime")
    op.execute("DROP POLICY owner_update_business ON businesses")
    op.execute("DROP TABLE business_publications")
    op.execute("DROP TABLE business_drafts")
    op.execute("ALTER TABLE businesses DROP COLUMN widget_settings")
