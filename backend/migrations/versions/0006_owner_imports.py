from alembic import op

revision = "0006"
down_revision = "0005"

SCOPE = """tenant = nullif(current_setting('assistant.tenant', true), '') AND
    EXISTS (SELECT 1 FROM business_memberships m WHERE m.tenant = {table}.tenant)"""


def upgrade():
    op.execute("""CREATE TABLE business_imports (
        tenant text NOT NULL REFERENCES businesses(public_id), id uuid NOT NULL,
        kind text NOT NULL CHECK (kind IN ('csv', 'txt', 'pdf', 'url')),
        source text NOT NULL, fingerprint text NOT NULL, raw text NOT NULL,
        creator uuid NOT NULL, version bigint NOT NULL DEFAULT 1,
        status text NOT NULL CHECK (status IN ('queued', 'review', 'failed', 'approved', 'removed', 'superseded')),
        preview jsonb, error text, attempts integer NOT NULL DEFAULT 0,
        created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
        PRIMARY KEY (tenant, id), UNIQUE (tenant, kind, source, fingerprint),
        FOREIGN KEY (tenant, creator) REFERENCES business_memberships (tenant, subject))""")
    op.execute("ALTER TABLE business_imports ENABLE ROW LEVEL SECURITY")
    op.execute(f"CREATE POLICY tenant_owner ON business_imports USING ({SCOPE.format(table='business_imports')})")
    op.execute("GRANT SELECT, INSERT, UPDATE ON business_imports TO assistant_runtime")
    for table in ("products", "product_variants", "inventory", "knowledge_documents", "knowledge_chunks"):
        scope = SCOPE.format(table=table)
        for action in ("INSERT", "UPDATE", "DELETE"):
            if (table not in {"knowledge_documents", "knowledge_chunks"} and action == "DELETE") or (table == "inventory" and action == "UPDATE"):
                continue
            condition = "WITH CHECK" if action == "INSERT" else "USING"
            op.execute(f"CREATE POLICY owner_import_{action.lower()} ON {table} AS RESTRICTIVE FOR {action} {condition} ({scope})")
            op.execute(f"GRANT {action} ON {table} TO assistant_runtime")


def downgrade():
    for table in ("products", "product_variants", "inventory", "knowledge_documents", "knowledge_chunks"):
        for action in ("INSERT", "UPDATE", "DELETE"):
            if (table not in {"knowledge_documents", "knowledge_chunks"} and action == "DELETE") or (table == "inventory" and action == "UPDATE"):
                continue
            op.execute(f"DROP POLICY owner_import_{action.lower()} ON {table}")
            op.execute(f"REVOKE {action} ON {table} FROM assistant_runtime")
    op.execute("GRANT UPDATE (available_quantity, version) ON inventory TO assistant_runtime")
    op.execute("DROP TABLE business_imports")
