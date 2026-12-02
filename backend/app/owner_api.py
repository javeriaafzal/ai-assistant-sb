from html import escape
from os import getenv
from uuid import uuid4

from fastapi import APIRouter, HTTPException
from sqlalchemy.exc import IntegrityError

from .agent import run_agent
from .contracts import Business, ChatInput, ChatReply, Contract, Slug
from .db import engine, execute, set_tenant
from .owner_auth import OwnerIdentity
from .owner_config import Draft, DraftEdit, PublishInput, RevertInput

router = APIRouter(prefix="/v1/owner", tags=["owner"])


class CreateBusiness(Contract):
    public_id: Slug
    config: Business


def set_owner(db, subject):
    execute(db, "SELECT set_config('assistant.owner', :subject, true)", subject=str(subject))


def require_membership(db, subject, tenant):
    set_owner(db, subject)
    set_tenant(db, tenant)
    found = execute(db, """SELECT tenant FROM business_memberships
        WHERE tenant = :tenant AND subject = :subject AND active AND role = 'owner'""",
        tenant=tenant, subject=subject).scalar()
    if found is None:
        raise HTTPException(404, "Business not found.")


@router.get("/businesses")
def list_businesses(subject: OwnerIdentity):
    with engine().begin() as db:
        set_owner(db, subject)
        rows = execute(db, """SELECT m.tenant AS public_id, b.configuration->>'name' AS name, b.published
            FROM business_memberships m JOIN businesses b ON m.tenant = b.public_id
            WHERE m.subject = :subject AND m.active ORDER BY m.tenant""", subject=subject).mappings()
        return [dict(row) for row in rows]


@router.post("/businesses", status_code=201)
def create_business(payload: CreateBusiness, subject: OwnerIdentity):
    try:
        Draft(config=payload.config)
    except ValueError:
        raise HTTPException(400, "Register an exact approved website origin.") from None
    try:
        with engine().begin() as db:
            set_owner(db, subject)
            execute(db, "SELECT public.create_owner_business(:tenant, CAST(:config AS jsonb))",
                    tenant=payload.public_id, config=payload.config.model_dump_json())
    except IntegrityError as exc:
        if getattr(exc.orig, "sqlstate", None) != "23505":
            raise
        raise HTTPException(409, "Business identifier is unavailable.") from None
    return {"public_id": payload.public_id, "published": False}


def draft_state(db, tenant):
    row = execute(db, "SELECT version, data FROM business_drafts WHERE tenant = :tenant", tenant=tenant).mappings().first()
    if row:
        return {"version": row["version"], "draft": row["data"]}
    config = execute(db, "SELECT configuration FROM businesses WHERE public_id = :tenant", tenant=tenant).scalar_one()
    return {"version": 0, "draft": Draft(config=Business.model_validate(config)).model_dump()}


@router.get("/businesses/{tenant}/config")
def get_config(tenant: Slug, subject: OwnerIdentity):
    with engine().begin() as db:
        require_membership(db, subject, tenant)
        state = draft_state(db, tenant)
        revisions = execute(db, """SELECT id, created_at FROM business_publications WHERE tenant = :tenant
            ORDER BY created_at DESC LIMIT 30""", tenant=tenant).mappings()
        return {**state, "publications": [dict(row) for row in revisions]}


def lock_configuration(db, tenant):
    execute(db, "SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))", key=f"owner-config/{tenant}")


@router.patch("/businesses/{tenant}/config")
def edit_config(tenant: Slug, payload: DraftEdit, subject: OwnerIdentity):
    with engine().begin() as db:
        require_membership(db, subject, tenant)
        lock_configuration(db, tenant)
        version = draft_state(db, tenant)["version"]
        if payload.expected_version != version:
            raise HTTPException(409, "Draft changed. Load the latest version.")
        execute(db, """INSERT INTO business_drafts (tenant, version, data) VALUES (:tenant, :version, CAST(:data AS jsonb))
            ON CONFLICT (tenant) DO UPDATE SET version = EXCLUDED.version, data = EXCLUDED.data""",
            tenant=tenant, version=version + 1, data=payload.model_dump_json(exclude={"expected_version"}))
        return draft_state(db, tenant)


def activate(db, tenant, draft):
    publication = uuid4()
    execute(db, """INSERT INTO business_publications (tenant, id, data)
        VALUES (:tenant, :id, CAST(:data AS jsonb))""",
        tenant=tenant, id=publication, data=draft.model_dump_json())
    execute(db, """UPDATE businesses SET published = true, configuration = CAST(:config AS jsonb),
        widget_settings = CAST(:widget AS jsonb) WHERE public_id = :tenant""",
        tenant=tenant, config=draft.config.model_copy(update={"assistant_tone": draft.tone}).model_dump_json(),
        widget=draft.model_dump_json(exclude={"config"}))
    return {"publication_id": str(publication)}


@router.post("/businesses/{tenant}/publish")
def publish(tenant: Slug, payload: PublishInput, subject: OwnerIdentity):
    with engine().begin() as db:
        require_membership(db, subject, tenant)
        lock_configuration(db, tenant)
        state = draft_state(db, tenant)
        if payload.expected_version != state["version"]:
            raise HTTPException(409, "Draft changed. Load the latest version.")
        return activate(db, tenant, Draft.model_validate(state["draft"]))


@router.post("/businesses/{tenant}/revert")
def revert(tenant: Slug, payload: RevertInput, subject: OwnerIdentity):
    with engine().begin() as db:
        require_membership(db, subject, tenant)
        lock_configuration(db, tenant)
        data = execute(db, """SELECT data FROM business_publications WHERE tenant = :tenant AND id = :id""",
                       tenant=tenant, id=payload.publication_id).scalar()
        if data is None:
            raise HTTPException(404, "Publication not found.")
        return activate(db, tenant, Draft.model_validate(data))


@router.get("/businesses/{tenant}/embed")
def embed(tenant: Slug, subject: OwnerIdentity):
    with engine().begin() as db:
        require_membership(db, subject, tenant)
        config = execute(db, """SELECT configuration FROM businesses WHERE public_id = :tenant AND published""",
                         tenant=tenant).scalar()
        if config is None:
            raise HTTPException(409, "Publish the assistant before embedding it.")
    widget = escape(getenv("PUBLIC_WIDGET_ORIGIN", "http://localhost:5175").rstrip("/"), quote=True)
    return {"snippet": f'<script src="{widget}/widget-v1.js" data-business-id="{tenant}" async></script>',
            "allowed_origins": config["allowed_origins"]}


@router.post("/businesses/{tenant}/config/preview", response_model=ChatReply)
def preview_config(tenant: Slug, payload: ChatInput, subject: OwnerIdentity):
    with engine().begin() as db:
        require_membership(db, subject, tenant)
        draft = Draft.model_validate(draft_state(db, tenant)["draft"])
        config = draft.config.model_copy(update={"assistant_tone": draft.tone})
        reply, status, _, _ = run_agent(db, tenant, config, payload.message, [], str(uuid4()))
        if status != "ok":
            raise HTTPException(503, "Draft preview could not finish. Try again.")
        return reply
