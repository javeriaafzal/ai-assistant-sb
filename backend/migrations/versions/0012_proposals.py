from alembic import op

revision = "0012"
down_revision = "0011"

OWNER = """tenant = nullif(current_setting('assistant.tenant', true), '')
 AND EXISTS (SELECT 1 FROM business_memberships m WHERE m.tenant = {table}.tenant
 AND m.active AND m.role = 'owner')"""


def upgrade():
    op.execute("""CREATE FUNCTION public.lock_active_owner() RETURNS boolean
        LANGUAGE sql SECURITY DEFINER SET search_path=pg_catalog AS $$
        SELECT EXISTS (SELECT 1 FROM public.business_memberships
          WHERE tenant=nullif(current_setting('assistant.tenant',true),'')
            AND subject::text=nullif(current_setting('assistant.owner',true),'')
            AND active AND role='owner' FOR SHARE) $$""")
    op.execute("REVOKE ALL ON FUNCTION public.lock_active_owner() FROM PUBLIC")
    op.execute("GRANT EXECUTE ON FUNCTION public.lock_active_owner() TO assistant_runtime")
    op.execute("""ALTER TABLE orders ADD COLUMN fulfillment text CHECK (fulfillment IN ('ready','collected')),
        ADD COLUMN fulfillment_version bigint NOT NULL DEFAULT 0""")
    op.execute("ALTER TABLE support_requests ADD COLUMN status_version bigint NOT NULL DEFAULT 0")
    op.execute("""CREATE FUNCTION bump_support_status_version() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN IF NEW.status IS DISTINCT FROM OLD.status THEN NEW.status_version := OLD.status_version + 1;
        END IF; RETURN NEW; END $$""")
    op.execute("""CREATE TRIGGER support_status_version BEFORE UPDATE OF status ON support_requests
        FOR EACH ROW EXECUTE FUNCTION bump_support_status_version()""")
    op.execute(f"CREATE POLICY approved_fulfillment ON orders FOR UPDATE USING ({OWNER.format(table='orders')})")
    op.execute("GRANT UPDATE (fulfillment,fulfillment_version) ON orders TO assistant_runtime")
    op.execute("""CREATE TABLE owner_proposals (
        tenant text NOT NULL, actor uuid NOT NULL, id uuid NOT NULL, payload jsonb NOT NULL,
        expected_version bigint NOT NULL, before_value jsonb NOT NULL,
        created_at timestamptz NOT NULL DEFAULT clock_timestamp(), expires_at timestamptz NOT NULL,
        status text NOT NULL DEFAULT 'pending' CHECK (status IN ('pending','approved','rejected','expired','stale')),
        decided_at timestamptz, approver uuid, PRIMARY KEY (tenant,actor,id),
        FOREIGN KEY (tenant,actor) REFERENCES business_memberships (tenant,subject),
        FOREIGN KEY (tenant,approver) REFERENCES business_memberships (tenant,subject))""")
    scope = OWNER.format(table="owner_proposals") + " AND actor::text = current_setting('assistant.owner',true)"
    op.execute("ALTER TABLE owner_proposals ENABLE ROW LEVEL SECURITY")
    op.execute(f"CREATE POLICY actor_proposals ON owner_proposals USING ({scope}) WITH CHECK ({scope})")
    op.execute("GRANT SELECT, INSERT ON owner_proposals TO assistant_runtime")
    op.execute("GRANT UPDATE (status,decided_at,approver) ON owner_proposals TO assistant_runtime")
    op.execute("CREATE INDEX owner_proposals_recent ON owner_proposals (tenant,actor,created_at DESC)")
    op.execute("""CREATE TABLE owner_action_audit (
        tenant text NOT NULL, actor uuid NOT NULL, id uuid NOT NULL, decision text NOT NULL,
        decided_at timestamptz NOT NULL, PRIMARY KEY (tenant,actor,id),
        FOREIGN KEY (tenant,actor,id) REFERENCES owner_proposals (tenant,actor,id))""")
    op.execute("ALTER TABLE owner_action_audit ENABLE ROW LEVEL SECURITY")
    op.execute("""CREATE FUNCTION public.record_owner_decision() RETURNS trigger
        LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog AS $$
        BEGIN
          IF OLD.status <> 'pending' OR NEW.status = 'pending' OR NEW.approver IS DISTINCT FROM NEW.actor
              OR NEW.decided_at IS NULL THEN RAISE EXCEPTION 'Invalid proposal decision'; END IF;
          INSERT INTO public.owner_action_audit (tenant,actor,id,decision,decided_at)
            VALUES (NEW.tenant,NEW.actor,NEW.id,NEW.status,NEW.decided_at);
          RETURN NEW;
        END $$""")
    op.execute("REVOKE ALL ON FUNCTION public.record_owner_decision() FROM PUBLIC")
    op.execute("""CREATE TRIGGER owner_decision AFTER UPDATE OF status ON owner_proposals
        FOR EACH ROW EXECUTE FUNCTION public.record_owner_decision()""")


def downgrade():
    op.execute("DROP FUNCTION public.lock_active_owner()")
    op.execute("DROP TRIGGER owner_decision ON owner_proposals")
    op.execute("DROP FUNCTION public.record_owner_decision()")
    op.execute("DROP TABLE owner_action_audit")
    op.execute("DROP TABLE owner_proposals")
    op.execute("REVOKE UPDATE (fulfillment,fulfillment_version) ON orders FROM assistant_runtime")
    op.execute("DROP POLICY approved_fulfillment ON orders")
    op.execute("ALTER TABLE orders DROP COLUMN fulfillment, DROP COLUMN fulfillment_version")
    op.execute("DROP TRIGGER support_status_version ON support_requests")
    op.execute("DROP FUNCTION bump_support_status_version()")
    op.execute("ALTER TABLE support_requests DROP COLUMN status_version")
