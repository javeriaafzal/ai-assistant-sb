import hashlib
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, HTTPException, Query, Request

from . import commerce
from .db import engine, execute
from .shopify_test import CreateCart, Offer, connector


def router(authenticate, rate_limit):
    routes = APIRouter(prefix="/v1/shopify-test", tags=["shopify-test"])

    def authorize(db, request):
        tenant, session, _ = authenticate(db, request)
        commerce.configure_scope(db, session)
        return {"tenant": tenant, "session": session}, connector(tenant)

    @routes.get("/products", response_model=list[Offer])
    def products(request: Request, query: Annotated[str, Query(max_length=100)] = ""):
        with engine().begin() as db:
            scope, shop = authorize(db, request)
        rate_limit(("shopify-test", scope["session"]), 30)
        return shop.products(query)

    @routes.post("/carts")
    def create_cart(request: Request, payload: CreateCart):
        fingerprint = hashlib.sha256(payload.model_dump_json().encode()).hexdigest()
        with engine().begin() as db:
            scope, shop = authorize(db, request)
            rate_limit(("shopify-test", scope["session"]), 30)
            key = {**scope, "id": payload.operation_id}
            inserted = execute(db, """INSERT INTO shopify_test_carts (tenant, session_id, id, fingerprint)
                VALUES (:tenant, :session, :id, :fingerprint) ON CONFLICT DO NOTHING RETURNING id""",
                **key, fingerprint=fingerprint).scalar()
            if inserted is None:
                existing = execute(db, """SELECT fingerprint, result FROM shopify_test_carts WHERE
                    tenant = :tenant AND session_id = :session AND id = :id""", **key).mappings().one()
                if existing["fingerprint"] != fingerprint:
                    raise HTTPException(409, "Cart operation ID was used with different items.")
                if existing["result"] is None:
                    raise HTTPException(409, "Cart status is uncertain. This operation will not be replayed.")
                return public_result(payload.operation_id, existing["result"])
        result = shop.create_cart(payload.lines)
        with engine().begin() as db:
            authorize(db, request)
            execute(db, """UPDATE shopify_test_carts SET result = CAST(:result AS jsonb)
                WHERE tenant = :tenant AND session_id = :session AND id = :id""",
                **key, result=result.model_dump_json())
        return public_result(payload.operation_id, result.model_dump())

    @routes.post("/carts/{cart_id}/checkout")
    def checkout(request: Request, cart_id: UUID):
        with engine().begin() as db:
            scope, shop = authorize(db, request)
            rate_limit(("shopify-test", scope["session"]), 30)
            result = execute(db, """SELECT result FROM shopify_test_carts WHERE
                tenant = :tenant AND session_id = :session AND id = :id""", **scope, id=cart_id).scalar()
            if result is None:
                raise HTTPException(404, "Ready test cart not found.")
        current = shop.read_cart(result["id"])
        if (current.total_minor, current.total_quantity, current.currency) != (
                result["total_minor"], result["total_quantity"], result["currency"]):
            raise HTTPException(409, "Shopify changed this cart. Review a fresh cart before checkout.")
        return {"mode": "shopify_test", "checkout_url": current.checkout_url}

    return routes


def public_result(cart_id, result):
    return {"id": str(cart_id), "mode": "shopify_test", "total_minor": result["total_minor"],
            "currency": result["currency"], "total_quantity": result["total_quantity"]}
