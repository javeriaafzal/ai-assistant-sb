import hashlib
import logging
import re
import secrets
from collections import OrderedDict, deque
from json import dumps
from threading import Lock
from time import monotonic
from uuid import uuid4

from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy.exc import SQLAlchemyError

from .agent import run_agent
from .commerce import configure_scope, settings as commerce_settings
from .commerce_api import router as commerce_router
from .contracts import ChatInput, ChatReply, SessionInput, Slug
from .db import engine, execute, set_tenant
from .repository import business, catalogue
from .shopify_api import router as shopify_router
from .shopify_test import shopify_selected
from .stripe_api import router as stripe_router
from .support import router as support_router
from .owner_operations import router as owner_operations_router
from .owner_assistant import router as owner_assistant_router
from .owner_proposals import router as owner_proposals_router
from .owner_notifications import router as owner_notifications_router
from .stripe_test import selected as stripe_selected
from .owner_api import router as owner_router
from .owner_login import router as owner_login_router
from .owner_import_api import router as owner_import_router

app = FastAPI(title="Small Business Assistant")
app.add_middleware(CORSMiddleware, allow_origins=["http://localhost:5175"],
                   allow_methods=["GET", "POST", "PATCH", "PUT", "DELETE"], allow_headers=["Authorization", "X-Business", "Content-Type", "Idempotency-Key"])
logger = logging.getLogger("uvicorn.error")
limits = OrderedDict()
lock = Lock()


def rate_limit(key, maximum):
    now = monotonic()
    with lock:
        while limits and next(iter(limits.values()))[-1] <= now - 60:
            limits.popitem(last=False)
        times = limits.setdefault(key, deque())
        while times and times[0] <= now - 60:
            times.popleft()
        if len(times) >= maximum or len(limits) > 4096:
            if not times:
                limits.pop(key, None)
            raise HTTPException(429, "Too many requests. Try again in a minute.")
        times.append(now)
        limits.move_to_end(key)


@app.middleware("http")
async def request_metadata(request, call_next):
    request.state.request_id = uuid4().hex
    if request.url.path.startswith("/v1/owner/"):
        auth = request.url.path.startswith("/v1/owner/auth/")
        ingest = request.method == "POST" and "/imports" in request.url.path
        owner_chat = request.method == "POST" and "/assistant/conversations/" in request.url.path and request.url.path.endswith("/messages")
        if request.method in {"POST", "PUT", "PATCH"}:
            length = request.headers.get("content-length", "0")
            if request.headers.get("transfer-encoding") or not length.isascii() or not length.isdecimal() or len(length) > 7 or int(length) > 750_000:
                return error(request, 413, "Owner request exceeds the body limit.")
        try:
            rate_limit(("owner-auth" if auth else ("owner-ingest" if ingest else ("owner-chat" if owner_chat else "owner")), request.client.host if request.client else ""),
                       20 if auth else (30 if ingest else (24 if owner_chat else 120)))
        except HTTPException as exc:
            return error(request, exc.status_code, exc.detail)
    response = await call_next(request)
    response.headers["X-Request-ID"] = request.state.request_id
    response.headers["Cache-Control"] = "no-store"
    return response


def error(request, status, message):
    return JSONResponse({"code": f"http_{status}", "message": message,
                         "request_id": request.state.request_id}, status_code=status)


@app.exception_handler(HTTPException)
def http_error(request, exc):
    return error(request, exc.status_code, exc.detail)


@app.exception_handler(RequestValidationError)
def validation_error(request, exc):
    return error(request, 400, "Invalid request.")


@app.exception_handler(SQLAlchemyError)
def database_error(request, exc):
    logger.warning("database_failure request_id=%s kind=%s", request.state.request_id, type(getattr(exc, "orig", exc)).__name__)
    return error(request, 503, "The service is temporarily unavailable.")


@app.get("/health")
def health():
    with engine().connect() as db:
        execute(db, "SELECT 1")
    return {"status": "ok"}


def require_business(db, tenant):
    set_tenant(db, tenant)
    config = business(db, tenant)
    if not config:
        raise HTTPException(404, "Business not found.")
    return config


@app.get("/v1/businesses/{public_id}/widget-config")
def widget_config(public_id: Slug, response: Response):
    with engine().begin() as db:
        config = require_business(db, public_id)
        commerce_enabled = commerce_settings(db, public_id).enabled
        widget = execute(db, "SELECT widget_settings FROM businesses WHERE public_id = :tenant AND published",
                         tenant=public_id).scalar() or {}
    response.headers["Content-Security-Policy"] = "frame-ancestors " + " ".join(config.allowed_origins)
    return {**config.model_dump(exclude={"enabled_tools"}), "commerce_enabled": commerce_enabled, "position": widget.get("position", "right"), "shopify_test": shopify_selected(public_id), "stripe_test": commerce_enabled and stripe_selected(public_id)}


def digest(token):
    return hashlib.sha256(token.encode()).hexdigest()


@app.post("/v1/sessions", status_code=201)
def create_session(payload: SessionInput, request: Request):
    rate_limit(("session", request.client.host if request.client else ""), 60)
    with engine().begin() as db:
        config = require_business(db, payload.public_id)
        if payload.embed_origin not in config.allowed_origins:
            raise HTTPException(403, "This origin is not authorized for the widget.")
        token = secrets.token_urlsafe(32)
        execute(db, "INSERT INTO conversations (tenant, id, digest, origin) VALUES (:tenant, :id, :digest, :origin)",
                tenant=payload.public_id, id=uuid4(), digest=digest(token), origin=payload.embed_origin)
    return {"token": token}


def authenticate(db, request):
    tenant = request.headers.get("X-Business", "")
    auth = request.headers.get("Authorization", "")
    match = re.fullmatch(r"Bearer ([A-Za-z0-9_-]{43})", auth)
    if not match or not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,63}", tenant):
        raise HTTPException(401, "An authorized session is required.")
    set_tenant(db, tenant)
    session = execute(db, """SELECT id, origin FROM conversations
        WHERE tenant = :tenant AND digest = :digest AND created_at > now() - interval '24 hours'""",
        tenant=tenant, digest=digest(match[1])).mappings().first()
    config = business(db, tenant) if session else None
    if not session or not config or session["origin"] not in config.allowed_origins:
        raise HTTPException(401, "An authorized session is required.")
    return tenant, session["id"], config


@app.get("/v1/products")
def products(request: Request):
    with engine().begin() as db:
        tenant, _, _ = authenticate(db, request)
        return catalogue(db, tenant)


def load_history(db, tenant, conversation, limit):
    rows = execute(db, """SELECT role, data FROM messages WHERE tenant = :tenant AND conversation_id = :conversation
        ORDER BY sequence DESC LIMIT :limit""", tenant=tenant, conversation=conversation, limit=limit).mappings()
    return [{"role": row["role"], **row["data"]} for row in reversed(list(rows))]


@app.get("/v1/chat/history")
def history(request: Request):
    with engine().begin() as db:
        tenant, conversation, _ = authenticate(db, request)
        return load_history(db, tenant, conversation, 100)


@app.post("/v1/chat", response_model=ChatReply)
def chat(payload: ChatInput, request: Request):
    started = monotonic()
    with engine().begin() as db:
        tenant, conversation, config = authenticate(db, request)
        rate_limit(("chat", conversation), 20)
        held = execute(db, "SELECT pg_try_advisory_xact_lock(hashtextextended(:key, 0))",
                       key=f"{tenant}/{conversation}").scalar()
        if not held:
            raise HTTPException(429, "A message is already being processed.")
        history = load_history(db, tenant, conversation, 12)
        context = [{"role": turn["role"], "message": turn["message"] if turn["role"] == "user" else "",
                    "product_ids": [p["id"] for p in turn.get("product_cards", [])]} for turn in history]
        run = uuid4()
        configure_scope(db, conversation)
        with db.begin_nested() as changes:
            reply, status, traces, usage = run_agent(
                db, tenant, config, payload.message, context, str(run),
                commerce_scope={"tenant": tenant, "session": conversation}, turn_id=payload.turn_id,
            )
            if status != "ok":
                changes.rollback()
        duration = int((monotonic() - started) * 1000)
        execute(db, "INSERT INTO agent_runs VALUES (:tenant, :id, :conversation, :status, :duration, :usage)",
                tenant=tenant, id=run, conversation=conversation, status=status, duration=duration, usage=usage)
        for step, (tool, result, elapsed) in enumerate(traces):
            execute(db, "INSERT INTO tool_executions VALUES (:tenant, :id, :step, :tool, :result, :elapsed)",
                    tenant=tenant, id=run, step=step, tool=tool, result=result, elapsed=elapsed)
        logger.info("agent_run id=%s tenant=%s status=%s duration_ms=%d tokens=%d", run, tenant, status, duration, usage)
        if status == "ok":
            for role, data in [("user", dumps({"message": payload.message})), ("assistant", reply.model_dump_json())]:
                execute(db, """INSERT INTO messages (tenant, conversation_id, role, data)
                    VALUES (:tenant, :conversation, :role, CAST(:data AS jsonb))""",
                    tenant=tenant, conversation=conversation, role=role, data=data)
    if status == "failed":
        raise HTTPException(503, reply.message)
    return reply
app.include_router(commerce_router(authenticate, rate_limit))

app.include_router(owner_router)

app.include_router(owner_login_router)

app.include_router(owner_import_router)

app.include_router(shopify_router(authenticate, rate_limit))

app.include_router(stripe_router(authenticate, rate_limit))

app.include_router(support_router(authenticate, rate_limit))
app.include_router(owner_operations_router)

app.include_router(owner_assistant_router)
app.include_router(owner_proposals_router)
app.include_router(owner_notifications_router)
