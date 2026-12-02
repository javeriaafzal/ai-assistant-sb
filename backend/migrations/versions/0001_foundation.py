from alembic import op

revision = "0001"
down_revision = None

TABLES = {
    "products": """id text, data jsonb NOT NULL,
        PRIMARY KEY (tenant, id)""",
    "product_variants": """id text, product_id text NOT NULL, data jsonb NOT NULL,
        PRIMARY KEY (tenant, id), FOREIGN KEY (tenant, product_id) REFERENCES products""",
    "knowledge_documents": """id text, label text NOT NULL, content text NOT NULL,
        PRIMARY KEY (tenant, id)""",
    "knowledge_chunks": """document_id text, part integer, model text, content text NOT NULL,
        embedding vector NOT NULL, PRIMARY KEY (tenant, document_id, part, model),
        FOREIGN KEY (tenant, document_id) REFERENCES knowledge_documents""",
    "conversations": """id uuid, digest text NOT NULL, origin text NOT NULL,
        created_at timestamptz NOT NULL DEFAULT now(), PRIMARY KEY (tenant, id), UNIQUE (tenant, digest)""",
    "messages": """conversation_id uuid, sequence bigint GENERATED ALWAYS AS IDENTITY,
        role text NOT NULL CHECK (role IN ('user', 'assistant')), data jsonb NOT NULL,
        created_at timestamptz NOT NULL DEFAULT now(), PRIMARY KEY (tenant, conversation_id, sequence),
        FOREIGN KEY (tenant, conversation_id) REFERENCES conversations""",
    "agent_runs": """id uuid, conversation_id uuid NOT NULL, status text NOT NULL,
        duration_ms integer NOT NULL, usage integer NOT NULL, PRIMARY KEY (tenant, id),
        FOREIGN KEY (tenant, conversation_id) REFERENCES conversations""",
    "tool_executions": """run_id uuid, step integer, tool text NOT NULL, status text NOT NULL,
        duration_ms integer NOT NULL, PRIMARY KEY (tenant, run_id, step),
        FOREIGN KEY (tenant, run_id) REFERENCES agent_runs""",
}


def upgrade():
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")
    op.execute("CREATE ROLE assistant_runtime LOGIN PASSWORD 'local-runtime' NOSUPERUSER NOBYPASSRLS")
    op.execute("CREATE TABLE businesses (public_id text PRIMARY KEY, configuration jsonb NOT NULL)")
    op.execute("ALTER TABLE businesses ENABLE ROW LEVEL SECURITY")
    op.execute("""CREATE POLICY business_scope ON businesses
        USING (public_id = nullif(current_setting('assistant.tenant', true), ''))""")
    op.execute("GRANT SELECT ON businesses TO assistant_runtime")
    for name, columns in TABLES.items():
        op.execute(f"CREATE TABLE {name} (tenant text REFERENCES businesses, {columns})")
        op.execute(f"ALTER TABLE {name} ENABLE ROW LEVEL SECURITY")
        op.execute(f"""CREATE POLICY tenant_scope ON {name}
            USING (tenant = nullif(current_setting('assistant.tenant', true), ''))
            WITH CHECK (tenant = nullif(current_setting('assistant.tenant', true), ''))""")
        rights = "SELECT, INSERT" if name in {"conversations", "messages", "agent_runs", "tool_executions"} else "SELECT"
        op.execute(f"GRANT {rights} ON {name} TO assistant_runtime")


def downgrade():
    for name in reversed(TABLES):
        op.execute(f"DROP TABLE {name}")
    op.execute("DROP TABLE businesses")
    op.execute("DROP ROLE assistant_runtime")
