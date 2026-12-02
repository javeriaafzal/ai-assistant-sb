from alembic import op

revision = "0013"
down_revision = "0012"

OWNER = """tenant = current_setting('assistant.tenant',true)
 AND actor::text = current_setting('assistant.owner',true)
 AND EXISTS (SELECT 1 FROM business_memberships m WHERE m.tenant={table}.tenant
 AND m.subject={table}.actor AND m.active AND m.role='owner')"""


def upgrade():
    op.execute("CREATE ROLE assistant_automation LOGIN PASSWORD 'local-automation' NOSUPERUSER NOBYPASSRLS")
    op.execute("GRANT SELECT ON businesses, business_memberships, inventory TO assistant_automation")
    op.execute("GRANT EXECUTE ON FUNCTION public.lock_active_owner() TO assistant_automation")
    op.execute("GRANT SELECT (tenant,id,snapshot,created_at,fulfillment) ON orders TO assistant_automation")
    op.execute("GRANT SELECT (tenant,id,reason,status,created_at) ON support_requests TO assistant_automation")
    op.execute("""CREATE TABLE automation_rules (
        tenant text PRIMARY KEY, actor uuid NOT NULL, revision bigint NOT NULL DEFAULT 1,
        settings jsonb NOT NULL, UNIQUE (tenant,actor),
        FOREIGN KEY (tenant,actor) REFERENCES business_memberships (tenant,subject))""")
    op.execute("""CREATE TABLE automation_jobs (
        tenant text NOT NULL REFERENCES businesses, key text NOT NULL, kind text NOT NULL,
        payload jsonb NOT NULL DEFAULT '{}', due_at timestamptz NOT NULL DEFAULT clock_timestamp(),
        status text NOT NULL DEFAULT 'pending', attempts integer NOT NULL DEFAULT 0,
        error text, PRIMARY KEY (tenant,key),
        CHECK (kind IN ('scan','inventory','briefing','test','capture')),
        CHECK (status IN ('pending','done','failed')))""")
    op.execute("CREATE INDEX automation_due ON automation_jobs (due_at,tenant,key) WHERE status='pending'")
    op.execute("""CREATE TABLE owner_notifications (
        tenant text NOT NULL, actor uuid NOT NULL, id uuid NOT NULL, event text NOT NULL,
        kind text NOT NULL, content jsonb NOT NULL, created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
        acknowledged_at timestamptz, delivery text NOT NULL,
        PRIMARY KEY (tenant,id), UNIQUE (tenant,event),
        FOREIGN KEY (tenant,actor) REFERENCES business_memberships (tenant,subject))""")
    op.execute("""CREATE TABLE owner_alert_episodes (
        tenant text NOT NULL REFERENCES businesses, rule text NOT NULL, target text NOT NULL,
        sequence bigint NOT NULL DEFAULT 0, active boolean NOT NULL DEFAULT false,
        PRIMARY KEY (tenant,rule,target))""")
    op.execute("""CREATE TABLE captured_owner_mail (
        tenant text NOT NULL, notification_id uuid NOT NULL,
        captured_at timestamptz NOT NULL DEFAULT clock_timestamp(),
        PRIMARY KEY (tenant,notification_id),
        FOREIGN KEY (tenant,notification_id) REFERENCES owner_notifications (tenant,id))""")
    for table in ("automation_rules", "automation_jobs", "owner_notifications", "owner_alert_episodes", "captured_owner_mail"):
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        scope = "true" if table in ("automation_rules", "automation_jobs") else "tenant=current_setting('assistant.tenant',true)"
        op.execute(f"CREATE POLICY automation_worker ON {table} TO assistant_automation USING ({scope})")
    op.execute("GRANT SELECT, UPDATE (revision) ON automation_rules TO assistant_automation")
    op.execute("GRANT SELECT, INSERT, UPDATE (due_at,status,attempts,error) ON automation_jobs TO assistant_automation")
    op.execute("GRANT SELECT, INSERT, UPDATE (delivery) ON owner_notifications TO assistant_automation")
    op.execute("GRANT SELECT, INSERT, UPDATE (sequence,active) ON owner_alert_episodes TO assistant_automation")
    op.execute("GRANT SELECT, INSERT ON captured_owner_mail TO assistant_automation")
    for table in ("automation_rules", "owner_notifications"):
        op.execute(f"CREATE POLICY owner_access ON {table} TO assistant_runtime USING ({OWNER.format(table=table)})")
        op.execute(f"GRANT SELECT ON {table} TO assistant_runtime")
    op.execute("GRANT INSERT, UPDATE (settings,revision) ON automation_rules TO assistant_runtime")
    op.execute("GRANT UPDATE (acknowledged_at) ON owner_notifications TO assistant_runtime")
    op.execute("""CREATE POLICY owner_test_job ON automation_jobs FOR INSERT TO assistant_runtime
        WITH CHECK (kind='test' AND tenant=current_setting('assistant.tenant',true)
        AND EXISTS (SELECT 1 FROM automation_rules r WHERE r.tenant=automation_jobs.tenant
        AND r.actor::text=current_setting('assistant.owner',true)))""")
    op.execute("GRANT INSERT (tenant,key,kind,payload) ON automation_jobs TO assistant_runtime")
    op.execute("""CREATE FUNCTION public.queue_inventory_evaluation() RETURNS trigger
        LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog AS $$
        BEGIN
          IF NEW.available_quantity IS DISTINCT FROM OLD.available_quantity
             AND EXISTS (SELECT 1 FROM public.automation_rules r WHERE r.tenant=NEW.tenant
                         AND r.settings->>'low_stock'='true') THEN
            INSERT INTO public.automation_jobs (tenant,key,kind,payload)
              VALUES (NEW.tenant, 'inventory/'||NEW.sku||'/'||NEW.version, 'inventory',
                jsonb_build_object('sku',NEW.sku,'quantity',NEW.available_quantity))
              ON CONFLICT DO NOTHING;
          END IF;
          RETURN NEW;
        END $$""")
    op.execute("REVOKE ALL ON FUNCTION public.queue_inventory_evaluation() FROM PUBLIC")
    op.execute("""CREATE TRIGGER queue_inventory_evaluation AFTER UPDATE OF available_quantity ON inventory
        FOR EACH ROW EXECUTE FUNCTION public.queue_inventory_evaluation()""")


def downgrade():
    op.execute("DROP TRIGGER queue_inventory_evaluation ON inventory")
    op.execute("DROP FUNCTION public.queue_inventory_evaluation()")
    for table in ("captured_owner_mail", "owner_alert_episodes", "owner_notifications", "automation_jobs", "automation_rules"):
        op.execute(f"DROP TABLE {table}")
    op.execute("DROP OWNED BY assistant_automation")
    op.execute("DROP ROLE assistant_automation")
