import json
import logging
from datetime import UTC, date, datetime, time, timedelta
from time import sleep
from uuid import uuid4
from zoneinfo import ZoneInfo

from sqlalchemy.exc import SQLAlchemyError

from .business_reads import Context, ReadArgs, sales
from .db import engine, execute, set_tenant
from .owner_api import set_owner
from .owner_notifications import Rules

logger = logging.getLogger(__name__)
RECOVERY = timedelta(hours=6)


def due_dates(now, timezone, briefing_at):
    zone = ZoneInfo(timezone)
    today = now.astimezone(zone).date()
    for day in (today - timedelta(days=1), today):
        # The first occurrence wins when clocks repeat. A skipped time moves
        # forward by the DST gap when converted to UTC.
        scheduled = datetime.combine(day, time.fromisoformat(briefing_at), zone).astimezone(UTC)
        if scheduled <= now <= scheduled + RECOVERY:
            yield day


def enqueue(db, tenant, key, kind, payload=None):
    execute(db, """INSERT INTO automation_jobs (tenant,key,kind,payload)
        VALUES (:tenant,:key,:kind,CAST(:payload AS jsonb)) ON CONFLICT DO NOTHING""",
        tenant=tenant, key=key, kind=kind, payload=json.dumps(payload or {}))


def schedule(db, now):
    rows = execute(db, """SELECT tenant,revision,settings FROM automation_rules
        WHERE settings->>'briefing'='true' OR settings->>'low_stock'='true'
           OR settings->>'overdue_pickups'='true' OR settings->>'open_escalations'='true'""").mappings()
    for row in rows:
        rules = Rules.model_validate(row["settings"])
        tenant = row["tenant"]
        if rules.low_stock or rules.overdue_pickups or rules.open_escalations:
            enqueue(db, tenant, f"scan/{int(now.timestamp()) // 300}", "scan")
        if rules.briefing:
            for day in due_dates(now, rules.timezone, rules.briefing_at):
                enqueue(db, tenant, f'briefing/{day}/{row["revision"]}', "briefing", {"date": str(day)})


def emit(db, tenant, actor, rules, event, kind, content):
    identifier = execute(db, """INSERT INTO owner_notifications (tenant,actor,id,event,kind,content,delivery)
        VALUES (:tenant,:actor,:id,:event,:kind,CAST(:content AS jsonb),:delivery)
        ON CONFLICT (tenant,event) DO NOTHING RETURNING id""",
        tenant=tenant, actor=actor, id=uuid4(), event=event, kind=kind,
        content=json.dumps(content), delivery="pending" if rules.capture_email else "in_app").scalar()
    if identifier:
        if rules.capture_email:
            enqueue(db, tenant, f"capture/{identifier}", "capture", {"id": str(identifier)})
        logger.info("notification=%s job=%s", identifier, kind)


def stock_episode(db, tenant, actor, rules, sku, quantity, threshold):
    state = execute(db, """INSERT INTO owner_alert_episodes (tenant,rule,target,sequence,active)
        VALUES (:tenant,'low_stock',:sku,CASE WHEN :breach THEN 1 ELSE 0 END,:breach)
        ON CONFLICT (tenant,rule,target) DO UPDATE
          SET active=excluded.active,
              sequence=owner_alert_episodes.sequence + CASE WHEN excluded.active THEN 1 ELSE 0 END
          WHERE owner_alert_episodes.active IS DISTINCT FROM excluded.active
        RETURNING sequence""", tenant=tenant, sku=sku, breach=quantity < threshold).scalar()
    if state is not None and quantity < threshold:
        emit(db, tenant, actor, rules, f"stock/{sku}/{state}", "low_stock",
             {"title": "Low stock", "sku": sku, "available": quantity, "threshold": threshold,
              "source": "Local inventory"})


def pickup_rows(db, tenant, now, delay=None):
    # Overdue alerts require an owner to have recorded readiness.
    condition = ("""fulfillment='ready' AND pickup_at < :end AND NOT EXISTS (
        SELECT 1 FROM owner_notifications n WHERE n.tenant=:tenant AND n.event='pickup/'||scheduled.id::text)"""
        if delay is not None else
        "fulfillment IS DISTINCT FROM 'collected' AND pickup_at>=:now AND pickup_at<:end")
    end = now - delay if delay is not None else now + timedelta(days=1)
    return execute(db, f"""WITH scheduled AS (
        SELECT id,snapshot->>'reference' AS reference,snapshot->>'status' AS mode,fulfillment,
               CAST(snapshot->'pickup'->>'starts_at' AS timestamptz) AS pickup_at
        FROM orders WHERE tenant=:tenant AND snapshot->>'status' IN ('confirmed_simulated','confirmed_test'))
        SELECT id,reference,mode,pickup_at FROM scheduled WHERE {condition} ORDER BY pickup_at,id LIMIT 50""",
        tenant=tenant, now=now, end=end).mappings().all()


def escalation_rows(db, tenant, cutoff):
    return execute(db, """SELECT id,status FROM support_requests
        WHERE tenant=:tenant AND status IN ('open','in_progress') AND created_at<=:cutoff
        AND NOT EXISTS (SELECT 1 FROM owner_notifications n WHERE n.tenant=:tenant
            AND n.event='escalation/'||support_requests.id::text)
        ORDER BY created_at,id LIMIT 50""", tenant=tenant, cutoff=cutoff).mappings().all()


def stock_rows(db, tenant):
    return execute(db, """SELECT sku,available_quantity FROM inventory
        WHERE tenant=:tenant AND active ORDER BY sku""", tenant=tenant).mappings()


def scan(db, tenant, actor, rules, context):
    if rules.low_stock and context.mode == "local":
        for row in stock_rows(db, tenant):
            stock_episode(db, tenant, actor, rules, row["sku"], row["available_quantity"], context.threshold)
    if rules.overdue_pickups and context.mode == "local":
        delay = timedelta(minutes=rules.pickup_delay_minutes)
        for row in pickup_rows(db, tenant, context.now, delay):
            emit(db, tenant, actor, rules, f'pickup/{row["id"]}', "overdue_pickup",
                 {"title": "Ready pickup overdue", "reference": row["reference"], "mode": row["mode"],
                  "scheduled_at": row["pickup_at"].astimezone(context.zone).isoformat(), "source": "Local orders"})
    if rules.open_escalations:
        for row in escalation_rows(db, tenant, context.now - timedelta(hours=rules.escalation_delay_hours)):
            emit(db, tenant, actor, rules, f'escalation/{row["id"]}', "open_escalation",
                 {"title": "Unresolved escalation", "reference": str(row["id"]), "status": row["status"],
                  "source": "Support inbox"})


def briefing(db, job, actor, rules, context):
    tenant = context.tenant
    day = date.fromisoformat(job["payload"]["date"]) if job["kind"] == "briefing" else context.now.date()
    report_context = Context(tenant, context.zone, datetime.combine(day, time.min, context.zone), context.threshold)
    report = sales(db, report_context, ReadArgs(period="yesterday"))
    local = context.mode == "local"
    pickups = pickup_rows(db, tenant, context.now) if local else None
    stock = [dict(row) for row in stock_rows(db, tenant) if row["available_quantity"] < context.threshold] if local else None
    open_count = execute(db, """SELECT count(*) FROM support_requests
        WHERE tenant=:tenant AND status IN ('open','in_progress')""", tenant=tenant).scalar()
    event = f"briefing/{day}" if job["kind"] == "briefing" else job["key"]
    emit(db, tenant, actor, rules, event, job["kind"], {
        "title": "Test briefing" if job["kind"] == "test" else "Daily briefing",
        "mode": context.mode, "timezone": context.zone.key, "checked_at": context.now.isoformat(),
        "sales": report.model_dump(mode="json"),
        "pickups_next_24_hours": [{"reference": row["reference"], "mode": row["mode"],
            "scheduled_at": row["pickup_at"].astimezone(context.zone).isoformat()} for row in pickups] if pickups is not None else None,
        "low_stock": stock[:50] if stock is not None else None, "open_escalations": open_count,
        "source": "Business records"})


def capture(db, job, rules, actor):
    scope = {"tenant": job["tenant"], "id": job["payload"]["id"], "actor": actor}
    kind = execute(db, """SELECT kind FROM owner_notifications
        WHERE tenant=:tenant AND actor=:actor AND id=:id AND delivery='pending'""", **scope).scalar()
    switches = {"briefing": rules.briefing, "test": True, "low_stock": rules.low_stock,
                "overdue_pickup": rules.overdue_pickups, "open_escalation": rules.open_escalations}
    enabled = rules.capture_email and switches.get(kind, False)
    if enabled:
        execute(db, """INSERT INTO captured_owner_mail (tenant,notification_id)
            VALUES (:tenant,:id) ON CONFLICT DO NOTHING""", **scope)
    execute(db, """UPDATE owner_notifications SET delivery=:delivery
        WHERE tenant=:tenant AND actor=:actor AND id=:id AND delivery='pending'""",
        delivery="captured" if enabled else "suppressed", **scope)


def process(db, job, now):
    tenant = job["tenant"]
    set_tenant(db, tenant)
    rule = execute(db, "SELECT actor,settings FROM automation_rules WHERE tenant=:tenant FOR SHARE",
                   tenant=tenant).mappings().first()
    if not rule:
        return
    actor = rule["actor"]
    set_owner(db, actor)
    eligible = execute(db, """SELECT widget_settings FROM businesses WHERE public_id=:tenant AND published
        AND EXISTS (SELECT 1 FROM business_memberships WHERE tenant=:tenant AND subject=:actor AND active AND role='owner')""",
        tenant=tenant, actor=actor).mappings().first()
    if eligible is None or not execute(db, "SELECT public.lock_active_owner()").scalar():
        if job["kind"] == "capture":
            capture(db, job, Rules(), actor)
        return
    rules = Rules.model_validate(rule["settings"])
    zone = ZoneInfo(rules.timezone)
    value = eligible["widget_settings"].get("low_stock_threshold", 3)
    threshold = value if type(value) is int and 1 <= value <= 9999 else 3
    context = Context(tenant, zone, now.astimezone(zone), threshold)
    kind = job["kind"]
    if kind == "capture":
        capture(db, job, rules, actor)
    elif kind == "inventory" and rules.low_stock and context.mode == "local":
        data = job["payload"]
        stock_episode(db, tenant, actor, rules, data["sku"], data["quantity"], context.threshold)
    elif kind == "scan":
        scan(db, tenant, actor, rules, context)
    elif kind == "test" or (kind == "briefing" and rules.briefing
          and date.fromisoformat(job["payload"]["date"]) in due_dates(now, rules.timezone, rules.briefing_at)):
        briefing(db, job, actor, rules, context)


def run_one(now):
    with engine().begin() as db:
        execute(db, "SET LOCAL statement_timeout='5000ms'")
        # Serialize scans and inventory events to preserve episode order across workers.
        if not execute(db, "SELECT pg_try_advisory_xact_lock(470019)").scalar():
            return False
        job = execute(db, """SELECT tenant,key,kind,payload,attempts FROM automation_jobs
            WHERE status='pending' AND due_at<=:now ORDER BY due_at,tenant,key LIMIT 1 FOR UPDATE""",
            now=now).mappings().first()
        if job is None:
            return False
        scope = {"tenant": job["tenant"], "key": job["key"]}
        try:
            with db.begin_nested():
                process(db, job, now)
        except (SQLAlchemyError, ValueError, KeyError, TypeError, OSError) as exc:
            attempts = job["attempts"] + 1
            failed = attempts >= 4
            execute(db, """UPDATE automation_jobs SET attempts=:attempts,status=:status,error=:error,due_at=:due
                WHERE tenant=:tenant AND key=:key""", **scope, attempts=attempts,
                status="failed" if failed else "pending", error=type(exc).__name__,
                due=now + timedelta(seconds=30 * 2 ** (attempts - 1)))
            if failed and job["kind"] == "capture":
                set_tenant(db, job["tenant"])
                execute(db, """UPDATE owner_notifications SET delivery='failed'
                    WHERE tenant=:tenant AND id=:id AND delivery='pending'""",
                    tenant=job["tenant"], id=job["payload"]["id"])
            logger.warning("automation tenant=%s kind=%s attempt=%s error=%s", job["tenant"], job["kind"],
                           attempts, type(exc).__name__)
        else:
            execute(db, """UPDATE automation_jobs SET status='done',attempts=attempts+1,error=NULL
                WHERE tenant=:tenant AND key=:key""", **scope)
        return True


def cycle(now):
    with engine().begin() as db:
        execute(db, "SET LOCAL statement_timeout='5000ms'")
        schedule(db, now)
    for _ in range(40):
        if not run_one(datetime.now(UTC)):
            break


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    while True:
        try:
            cycle(datetime.now(UTC))
        except (SQLAlchemyError, ValueError, KeyError, TypeError, OSError) as exc:
            logger.warning("automation cycle failed: %s", type(exc).__name__)
        sleep(10)
