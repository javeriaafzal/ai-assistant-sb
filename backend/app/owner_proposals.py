import json
import re
from typing import Annotated, Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, HTTPException
from pydantic import Field, TypeAdapter

from .commerce_adapter import uses_remote_catalogue
from .contracts import Contract, Slug
from .db import engine, execute
from .owner_api import require_membership
from .owner_auth import OwnerIdentity

router = APIRouter(prefix="/v1/owner/businesses/{tenant}/proposals", tags=["owner proposals"])


class InventoryChange(Contract):
    kind: Literal["inventory"] = "inventory"
    target: Slug
    value: Annotated[int, Field(ge=0, le=1_000_000)]


class FulfillmentChange(Contract):
    kind: Literal["fulfillment"] = "fulfillment"
    target: UUID
    value: Literal["ready", "collected"]


class EscalationChange(Contract):
    kind: Literal["escalation"] = "escalation"
    target: UUID
    value: Literal["open", "in_progress", "resolved"]


Action = Annotated[InventoryChange | FulfillmentChange | EscalationChange, Field(discriminator="kind")]
action_model = TypeAdapter(Action)
UUID_TEXT = r"[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}"
STOCK_COMMAND = r"(?:set|adjust|correct) (?:available )?(?:stock|inventory)(?: for)? ([a-z0-9][a-z0-9-]{0,63}) to ([0-9]{1,7})(?: units)?"


def requested_action(question: str) -> Action | None:
    query = question.casefold().strip().rstrip(".")
    match = re.fullmatch(STOCK_COMMAND, query)
    if match and int(match[2]) <= 1_000_000:
        return InventoryChange(target=match[1], value=int(match[2]))
    match = re.fullmatch(rf"mark (order|escalation) ({UUID_TEXT}) (ready|collected|open|in progress|resolved)", query)
    if match:
        value = match[3].replace(" ", "_")
        if match[1] == "order" and value in ("ready", "collected"):
            return FulfillmentChange(target=UUID(match[2]), value=value)
        if match[1] == "escalation" and value in ("open", "in_progress", "resolved"):
            return EscalationChange(target=UUID(match[2]), value=value)
    return None


TARGETS = {
    "inventory": ("inventory", "sku", "available_quantity", "version",
                  "AND active"),
    "fulfillment": ("orders", "id", "fulfillment", "fulfillment_version",
                    ("AND snapshot->>'status' IN ('confirmed_simulated','confirmed_test') "
                    "AND snapshot->'pickup'->>'starts_at' IS NOT NULL")),
    "escalation": ("support_requests", "id", "status", "status_version", ""),
}
REASONS = {
    "inventory": "Owner requested a correction to available units. Reserved units remain held.",
    "fulfillment": "Owner requested a recorded pickup status change.",
    "escalation": "Owner requested an escalation status change.",
}


def read_target(db, tenant, action, *, lock=False):
    if action.kind != "escalation" and uses_remote_catalogue(tenant):
        return None
    table, key, field, version, condition = TARGETS[action.kind]
    locking = "FOR UPDATE" if lock else ""
    rows = execute(db, f"""SELECT {field} AS value, {version} AS version FROM {table}
        WHERE tenant=:tenant AND {key}=:target {condition} LIMIT 2 {locking}""",
        tenant=tenant, target=action.target).mappings().all()
    return rows[0] if len(rows) == 1 else None


def valid_transition(action, before):
    if action.kind == "fulfillment":
        return (before, action.value) in {(None, "ready"), ("ready", "collected")}
    return before != action.value


def prepare(db, tenant, actor, action):
    require_membership(db, actor, tenant)
    current = read_target(db, tenant, action)
    if current is None or not valid_transition(action, current["value"]):
        return None
    identifier = uuid4()
    execute(db, """INSERT INTO owner_proposals (tenant,actor,id,payload,expected_version,before_value,expires_at)
        VALUES (:tenant,:actor,:id,CAST(:payload AS jsonb),:version,CAST(:before AS jsonb),
        clock_timestamp()+interval '15 minutes')""", tenant=tenant, actor=actor, id=identifier,
        payload=action.model_dump_json(), before=json.dumps(current["value"]), version=current["version"])
    return identifier


def apply_action(db, tenant, action, expected):
    table, key, field, version, condition = TARGETS[action.kind]
    bump = "" if action.kind == "escalation" else f", {version}={version}+1"
    return execute(db, f"""UPDATE {table} SET {field}=:value {bump} WHERE tenant=:tenant AND {key}=:target
        AND {version}=:expected {condition} RETURNING {key}""",
        value=action.value, tenant=tenant, target=action.target, expected=expected).scalar() is not None


@router.get("")
def index(tenant: Slug, subject: OwnerIdentity):
    with engine().begin() as db:
        require_membership(db, subject, tenant)
        rows = execute(db, """SELECT id,payload,before_value,expected_version,created_at,expires_at,
            CASE WHEN status='pending' AND expires_at<=clock_timestamp() THEN 'expired' ELSE status END AS status,
            decided_at,approver FROM owner_proposals
            WHERE tenant=:tenant AND actor=:actor ORDER BY created_at DESC LIMIT 50""",
            tenant=tenant, actor=subject).mappings()
        return [dict(row, reason=REASONS[row["payload"]["kind"]]) for row in rows]


def decide(tenant, subject, identifier, approve):
    scope = {"tenant": tenant, "actor": subject, "id": identifier}
    with engine().begin() as db:
        require_membership(db, subject, tenant)
        proposal = execute(db, """SELECT payload,before_value,expected_version,status,expires_at
            FROM owner_proposals WHERE tenant=:tenant AND actor=:actor AND id=:id FOR UPDATE""",
            **scope).mappings().first()
        if proposal is None:
            raise HTTPException(404, "Proposal not found.")
        status = proposal["status"]
        if status != "pending":
            return {"id": identifier, "status": status}
        if not execute(db, "SELECT public.lock_active_owner()").scalar():
            raise HTTPException(404, "Business not found.")
        if execute(db, "SELECT clock_timestamp() >= :expiry", expiry=proposal["expires_at"]).scalar():
            status = "expired"
        elif not approve:
            status = "rejected"
        else:
            action = action_model.validate_json(json.dumps(proposal["payload"]))
            current = read_target(db, tenant, action, lock=True)
            require_membership(db, subject, tenant)
            status = "stale"
            if execute(db, "SELECT clock_timestamp() >= :expiry", expiry=proposal["expires_at"]).scalar():
                status = "expired"
            elif (current is not None and current["version"] == proposal["expected_version"]
                  and current["value"] == proposal["before_value"] and valid_transition(action, current["value"])
                  and apply_action(db, tenant, action, proposal["expected_version"])):
                status = "approved"
        execute(db, """UPDATE owner_proposals SET status=:status, decided_at=clock_timestamp(), approver=:actor
            WHERE tenant=:tenant AND actor=:actor AND id=:id""", status=status, **scope)
        return {"id": identifier, "status": status}


@router.post("/{identifier}/approve")
def approve(tenant: Slug, identifier: UUID, subject: OwnerIdentity):
    return decide(tenant, subject, identifier, True)


@router.post("/{identifier}/reject")
def reject(tenant: Slug, identifier: UUID, subject: OwnerIdentity):
    return decide(tenant, subject, identifier, False)
