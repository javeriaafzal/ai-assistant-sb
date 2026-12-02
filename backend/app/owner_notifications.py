from datetime import time
from typing import Annotated
from uuid import UUID
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import APIRouter, HTTPException, Query
from pydantic import Field, field_validator

from .contracts import Contract, Slug
from .db import engine, execute
from .owner_api import require_membership
from .owner_assistant import context
from .owner_auth import OwnerIdentity

router = APIRouter(prefix="/v1/owner/businesses/{tenant}", tags=["owner notifications"])


class Rules(Contract):
    timezone: str = "UTC"
    briefing_at: str = "08:00"
    briefing: bool = False
    low_stock: bool = False
    overdue_pickups: bool = False
    open_escalations: bool = False
    pickup_delay_minutes: Annotated[int, Field(ge=15, le=1440)] = 60
    escalation_delay_hours: Annotated[int, Field(ge=1, le=720)] = 24
    capture_email: bool = False

    @field_validator("timezone")
    @classmethod
    def zone(cls, value):
        try:
            ZoneInfo(value)
        except (ZoneInfoNotFoundError, ValueError):
            raise ValueError("Use an IANA timezone.") from None
        return value

    @field_validator("briefing_at")
    @classmethod
    def clock(cls, value):
        try:
            if len(value) == 5 and time.fromisoformat(value).isoformat(timespec="minutes") == value:
                return value
        except ValueError:
            pass
        raise ValueError("Use HH:MM in 24-hour local time.")


class RuleEdit(Contract):
    revision: Annotated[int, Field(ge=0)]
    settings: Rules


def current_rules(db, tenant, actor):
    return execute(db, """SELECT revision,settings FROM automation_rules
        WHERE tenant=:tenant AND actor=:actor""", tenant=tenant, actor=actor).mappings().first()


@router.get("/automation-rules")
@router.get("/notification-preferences")
def get_rules(tenant: Slug, subject: OwnerIdentity):
    with engine().begin() as db:
        require_membership(db, subject, tenant)
        row = current_rules(db, tenant, subject)
        if row:
            return dict(row)
        _, current = context(db, tenant)
        return {"revision": 0, "settings": Rules(timezone=current.zone.key)}


@router.put("/automation-rules")
@router.put("/notification-preferences")
def set_rules(tenant: Slug, subject: OwnerIdentity, payload: RuleEdit):
    with engine().begin() as db:
        require_membership(db, subject, tenant)
        values = {"tenant": tenant, "actor": subject,
                  "data": payload.settings.model_dump_json(), "revision": payload.revision}
        if payload.revision == 0:
            count = execute(db, """INSERT INTO automation_rules (tenant,actor,settings)
                VALUES (:tenant,:actor,CAST(:data AS jsonb)) ON CONFLICT (tenant) DO NOTHING""", **values).rowcount
        else:
            count = execute(db, """UPDATE automation_rules SET settings=CAST(:data AS jsonb), revision=revision+1
                WHERE tenant=:tenant AND actor=:actor AND revision=:revision""", **values).rowcount
        if not count:
            raise HTTPException(409, "Settings changed or another owner manages notifications for this business.")
        return {"revision": payload.revision + 1, "settings": payload.settings}


@router.get("/notifications")
def inbox(tenant: Slug, subject: OwnerIdentity, limit: Annotated[int, Query(ge=1, le=50)] = 20,
          offset: Annotated[int, Query(ge=0, le=1000)] = 0):
    with engine().begin() as db:
        require_membership(db, subject, tenant)
        rows = execute(db, """SELECT id,kind,content,created_at,acknowledged_at,delivery FROM owner_notifications
            WHERE tenant=:tenant AND actor=:actor ORDER BY created_at DESC,id LIMIT :limit OFFSET :offset""",
            tenant=tenant, actor=subject, limit=limit, offset=offset).mappings()
        return [dict(row) for row in rows]


@router.post("/notifications/{identifier}/acknowledge")
def acknowledge(tenant: Slug, identifier: UUID, subject: OwnerIdentity):
    with engine().begin() as db:
        require_membership(db, subject, tenant)
        count = execute(db, """UPDATE owner_notifications SET acknowledged_at=coalesce(acknowledged_at,clock_timestamp())
            WHERE tenant=:tenant AND actor=:actor AND id=:id""", tenant=tenant, actor=subject, id=identifier).rowcount
        if not count:
            raise HTTPException(404, "Notification not found.")
        return {"acknowledged": True}


@router.post("/automation/briefing/test", status_code=202)
def test_briefing(tenant: Slug, subject: OwnerIdentity):
    with engine().begin() as db:
        require_membership(db, subject, tenant)
        if not current_rules(db, tenant, subject):
            raise HTTPException(409, "Save notification settings before queuing a test briefing.")
        execute(db, """INSERT INTO automation_jobs (tenant,key,kind)
            VALUES (:tenant,'test/'||floor(extract(epoch FROM clock_timestamp())/60)::text,'test')
            ON CONFLICT DO NOTHING""", tenant=tenant)
        return {"queued": True}
