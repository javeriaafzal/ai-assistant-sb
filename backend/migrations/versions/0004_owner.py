from alembic import op

revision = "0004"
down_revision = "0003"


def upgrade():
    op.execute("ALTER TABLE businesses ADD COLUMN published boolean NOT NULL DEFAULT true")
    op.execute("CREATE TABLE owner_identities (subject uuid PRIMARY KEY)")
    op.execute("""CREATE TABLE business_memberships (
        tenant text NOT NULL REFERENCES businesses(public_id),
        subject uuid NOT NULL REFERENCES owner_identities,
        role text NOT NULL CHECK (role = 'owner'),
        active boolean NOT NULL DEFAULT true,
        PRIMARY KEY (tenant, subject))""")
    op.execute("CREATE INDEX owner_memberships_subject ON business_memberships (subject, tenant)")
    op.execute("ALTER TABLE business_memberships ENABLE ROW LEVEL SECURITY")
    identity = "subject::text = nullif(current_setting('assistant.owner', true), '')"
    op.execute(f"CREATE POLICY memberships_owner ON business_memberships FOR SELECT USING ({identity} AND active)")
    op.execute("GRANT SELECT ON business_memberships TO assistant_runtime")
    op.execute("DROP POLICY business_scope ON businesses")
    op.execute("""CREATE POLICY business_scope ON businesses FOR SELECT
        USING (published AND public_id = nullif(current_setting('assistant.tenant', true), ''))""")
    op.execute("""CREATE POLICY owner_read_business ON businesses FOR SELECT
        USING (EXISTS (SELECT 1 FROM business_memberships WHERE tenant = public_id))""")
    op.execute("""CREATE FUNCTION public.create_owner_business(new_id text, new_config jsonb)
        RETURNS void LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog AS $$
        DECLARE owner_subject uuid := nullif(current_setting('assistant.owner', true), '')::uuid;
        BEGIN
            IF owner_subject IS NULL OR new_id !~ '^[a-z0-9][a-z0-9-]{0,63}$' THEN
                RAISE EXCEPTION 'Invalid owner bootstrap' USING ERRCODE = '42501';
            END IF;
            INSERT INTO public.owner_identities (subject) VALUES (owner_subject) ON CONFLICT DO NOTHING;
            INSERT INTO public.businesses (public_id, configuration, published)
                VALUES (new_id, new_config, false);
            INSERT INTO public.business_memberships (tenant, subject, role)
                VALUES (new_id, owner_subject, 'owner');
        END $$""")
    op.execute("REVOKE ALL ON FUNCTION public.create_owner_business(text, jsonb) FROM PUBLIC")
    op.execute("GRANT EXECUTE ON FUNCTION public.create_owner_business(text, jsonb) TO assistant_runtime")


def downgrade():
    op.execute("DROP FUNCTION public.create_owner_business(text, jsonb)")
    op.execute("DROP POLICY owner_read_business ON businesses")
    op.execute("DROP POLICY business_scope ON businesses")
    op.execute("""CREATE POLICY business_scope ON businesses
        USING (public_id = nullif(current_setting('assistant.tenant', true), ''))""")
    op.execute("DROP TABLE business_memberships")
    op.execute("DROP TABLE owner_identities")
    op.execute("ALTER TABLE businesses DROP COLUMN published")
