from alembic import op

revision = "0003"
down_revision = "0002"

TABLES = {
    "checkout_quotes": ("""cart_id uuid NOT NULL, cart_version bigint NOT NULL,
        pickup_slot_id uuid NOT NULL, snapshot jsonb NOT NULL, expires_at timestamptz NOT NULL,
        used boolean NOT NULL DEFAULT false,
        FOREIGN KEY (tenant, session_id, cart_id) REFERENCES carts,
        FOREIGN KEY (tenant, pickup_slot_id) REFERENCES pickup_slots""", "SELECT, INSERT, UPDATE (used)"),
    "orders": ("""quote_id uuid NOT NULL, snapshot jsonb NOT NULL,
        created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
        UNIQUE (tenant, session_id, quote_id),
        FOREIGN KEY (tenant, session_id, quote_id) REFERENCES checkout_quotes""", "SELECT, INSERT"),
    "order_items": ("""order_id uuid NOT NULL, snapshot jsonb NOT NULL,
        FOREIGN KEY (tenant, session_id, order_id) REFERENCES orders""", "SELECT, INSERT"),
}


def upgrade():
    for name, (columns, grants) in TABLES.items():
        op.execute(f"""CREATE TABLE {name} (
            tenant text NOT NULL, session_id uuid NOT NULL, id uuid NOT NULL,
            PRIMARY KEY (tenant, session_id, id),
            FOREIGN KEY (tenant, session_id) REFERENCES conversations, {columns})""")
        op.execute(f"ALTER TABLE {name} ENABLE ROW LEVEL SECURITY")
        scope = """tenant = nullif(current_setting('assistant.tenant', true), '')
            AND session_id::text = nullif(current_setting('assistant.session', true), '')"""
        op.execute(f"CREATE POLICY commerce_scope ON {name} USING ({scope}) WITH CHECK ({scope})")
        op.execute(f"GRANT {grants} ON {name} TO assistant_runtime")
    op.execute("GRANT UPDATE (available_quantity, version) ON inventory TO assistant_runtime")
    op.execute("GRANT UPDATE (used_capacity, version) ON pickup_slots TO assistant_runtime")
    op.execute("CREATE INDEX order_items_order ON order_items (tenant, session_id, order_id)")


def downgrade():
    op.execute("REVOKE UPDATE (used_capacity, version) ON pickup_slots FROM assistant_runtime")
    op.execute("REVOKE UPDATE (available_quantity, version) ON inventory FROM assistant_runtime")
    for name in reversed(TABLES):
        op.execute(f"DROP TABLE {name}")
