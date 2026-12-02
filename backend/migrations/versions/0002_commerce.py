from alembic import op

revision = "0002"
down_revision = "0001"

TABLES = {
    "commerce_settings": ("config jsonb NOT NULL, PRIMARY KEY (tenant)", "SELECT"),
    "inventory": ("""sku text NOT NULL, product_id text, variant_id text,
        active boolean NOT NULL DEFAULT true,
        available_quantity integer NOT NULL CHECK (available_quantity >= 0),
        version bigint NOT NULL DEFAULT 0,
        PRIMARY KEY (tenant, sku),
        CHECK (num_nonnulls(product_id, variant_id) = 1 AND sku = coalesce(product_id, variant_id)),
        FOREIGN KEY (tenant, product_id) REFERENCES products,
        FOREIGN KEY (tenant, variant_id) REFERENCES product_variants""", "SELECT"),
    "product_options": ("""sku text NOT NULL, option_key text NOT NULL, rule jsonb NOT NULL,
        PRIMARY KEY (tenant, sku, option_key), FOREIGN KEY (tenant, sku) REFERENCES inventory""", "SELECT"),
    "pickup_slots": ("""id uuid NOT NULL, starts_at timestamptz NOT NULL, ends_at timestamptz NOT NULL,
        active boolean NOT NULL DEFAULT true,
        capacity integer NOT NULL CHECK (capacity > 0), used_capacity integer NOT NULL DEFAULT 0,
        version bigint NOT NULL DEFAULT 0,
        CHECK (ends_at > starts_at AND used_capacity BETWEEN 0 AND capacity),
        UNIQUE (tenant, starts_at), PRIMARY KEY (tenant, id)""", "SELECT"),
    "carts": ("""session_id uuid NOT NULL, id uuid NOT NULL, version bigint NOT NULL DEFAULT 0,
        status text NOT NULL DEFAULT 'open' CHECK (status IN ('open', 'closed')),
        pickup_slot_id uuid, PRIMARY KEY (tenant, session_id, id),
        FOREIGN KEY (tenant, session_id) REFERENCES conversations,
        FOREIGN KEY (tenant, pickup_slot_id) REFERENCES pickup_slots""", "SELECT, INSERT, UPDATE"),
    "cart_items": ("""session_id uuid NOT NULL, cart_id uuid NOT NULL, id uuid NOT NULL,
        sku text NOT NULL, quantity integer NOT NULL CHECK (quantity BETWEEN 1 AND 99),
        options jsonb NOT NULL, PRIMARY KEY (tenant, session_id, cart_id, id),
        FOREIGN KEY (tenant, session_id, cart_id) REFERENCES carts,
        FOREIGN KEY (tenant, sku) REFERENCES inventory""", "SELECT, INSERT, UPDATE, DELETE"),
    "commerce_mutations": ("""session_id uuid NOT NULL, operation text NOT NULL, id uuid NOT NULL,
        fingerprint text NOT NULL, result jsonb NOT NULL,
        PRIMARY KEY (tenant, session_id, operation, id),
        FOREIGN KEY (tenant, session_id) REFERENCES conversations""", "SELECT, INSERT"),
    "commerce_audit": ("""session_id uuid NOT NULL, id uuid NOT NULL, operation text NOT NULL,
        outcome text NOT NULL, created_at timestamptz NOT NULL DEFAULT now(),
        PRIMARY KEY (tenant, session_id, id), FOREIGN KEY (tenant, session_id) REFERENCES conversations""", "INSERT"),
}


def upgrade():
    for name, (columns, grants) in TABLES.items():
        op.execute(f"CREATE TABLE {name} (tenant text NOT NULL REFERENCES businesses, {columns})")
        op.execute(f"ALTER TABLE {name} ENABLE ROW LEVEL SECURITY")
        scope = "tenant = nullif(current_setting('assistant.tenant', true), '')"
        if "session_id uuid" in columns:
            scope += " AND session_id::text = nullif(current_setting('assistant.session', true), '')"
        op.execute(f"CREATE POLICY commerce_scope ON {name} USING ({scope}) WITH CHECK ({scope})")
        op.execute(f"GRANT {grants} ON {name} TO assistant_runtime")
    op.execute("CREATE UNIQUE INDEX carts_one_open ON carts (tenant, session_id) WHERE status = 'open'")


def downgrade():
    for name in reversed(TABLES):
        op.execute(f"DROP TABLE {name}")
