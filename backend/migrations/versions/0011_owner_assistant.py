from alembic import op

revision = "0011"
down_revision = "0010"


def upgrade():
    op.execute("""CREATE POLICY owner_business_insights ON order_items FOR SELECT USING (
        tenant = nullif(current_setting('assistant.tenant', true), '') AND
        EXISTS (SELECT 1 FROM business_memberships m WHERE m.tenant = order_items.tenant
            AND m.active AND m.role = 'owner'))""")
    op.execute("""CREATE TABLE owner_conversations (
        tenant text NOT NULL, actor uuid NOT NULL, id uuid NOT NULL,
        created_at timestamptz NOT NULL DEFAULT clock_timestamp(), archived_at timestamptz,
        PRIMARY KEY (tenant, actor, id),
        FOREIGN KEY (tenant, actor) REFERENCES business_memberships (tenant, subject))""")
    op.execute("""CREATE TABLE owner_messages (
        tenant text NOT NULL, actor uuid NOT NULL, conversation_id uuid NOT NULL, id uuid NOT NULL,
        sequence bigint GENERATED ALWAYS AS IDENTITY,
        role text NOT NULL CHECK (role IN ('owner', 'assistant')),
        body jsonb NOT NULL, created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
        PRIMARY KEY (tenant, actor, conversation_id, id),
        FOREIGN KEY (tenant, actor, conversation_id) REFERENCES owner_conversations (tenant, actor, id))""")
    for table in ("owner_conversations", "owner_messages"):
        scope = f"""tenant = nullif(current_setting('assistant.tenant', true), '')
            AND actor::text = nullif(current_setting('assistant.owner', true), '')
            AND EXISTS (SELECT 1 FROM business_memberships m WHERE m.tenant = {table}.tenant
                AND m.subject = {table}.actor AND m.active AND m.role = 'owner')"""
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"CREATE POLICY owner_scope ON {table} USING ({scope}) WITH CHECK ({scope})")
        op.execute(f"GRANT SELECT, INSERT ON {table} TO assistant_runtime")
    op.execute("GRANT UPDATE (archived_at) ON owner_conversations TO assistant_runtime")
    op.execute("CREATE INDEX owner_history_sequence ON owner_messages (tenant, actor, conversation_id, sequence)")
    op.execute("CREATE INDEX owner_conversations_recent ON owner_conversations (tenant, actor, created_at DESC)")


def downgrade():
    op.execute("DROP POLICY owner_business_insights ON order_items")
    op.execute("DROP TABLE owner_messages")
    op.execute("DROP TABLE owner_conversations")
