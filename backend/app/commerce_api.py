from uuid import UUID

from fastapi import APIRouter, Header, HTTPException, Request

from . import commerce
from .commerce_contracts import AddCartItem, CartItemInput, CartVersion, PrepareQuote, ConfirmQuote, SelectPickup
from .contracts import CartSummary, CheckoutQuote, InventoryStatus, PickupSlot, SimulatedReceipt, Slug
from .db import engine, execute
from .commerce_adapter import LocalCommerce


def router(authenticate, rate_limit):
    routes = APIRouter(prefix="/v1")

    def authorize(db, request, write=False):
        tenant, session, _ = authenticate(db, request)
        if write:
            rate_limit(("commerce", session), 60)
        commerce.configure_scope(db, session)
        config = commerce.settings(db, tenant)
        if not config.enabled:
            raise HTTPException(403, "Commerce is disabled for this business.")
        return {"tenant": tenant, "session": session}, config

    @routes.get("/commerce/products")
    def products(request: Request):
        with engine().begin() as db:
            scope, config = authorize(db, request)
            adapter = LocalCommerce(db, scope, config)
            entries = []
            for product in adapter.products():
                stock = adapter.availability(product.id)
                if stock.status != "unknown":
                    entries.append({"product": product, "inventory": stock,
                                    "options": adapter.options(product.id)})
            return entries

    @routes.get("/inventory/{sku}", response_model=InventoryStatus)
    def inventory(request: Request, sku: Slug):
        with engine().begin() as db:
            scope, config = authorize(db, request)
            return LocalCommerce(db, scope, config).availability(sku)

    @routes.get("/product-options/{sku}")
    def options(request: Request, sku: Slug):
        with engine().begin() as db:
            scope, _ = authorize(db, request)
            commerce.availability(db, scope["tenant"], sku)
            return commerce.option_rules(db, scope["tenant"], sku)

    @routes.get("/cart", response_model=CartSummary)
    def cart(request: Request):
        with engine().begin() as db:
            scope, config = authorize(db, request)
            return LocalCommerce(db, scope, config).cart()

    def mutate(request, operation, payload, item_id=None):
        with engine().begin() as db:
            scope, config = authorize(db, request, write=True)
            return LocalCommerce(db, scope, config).mutate(operation, payload, item_id)

    @routes.post("/cart/items", response_model=CartSummary)
    def add(request: Request, payload: AddCartItem):
        return mutate(request, "add", payload)

    @routes.patch("/cart/items/{item_id}", response_model=CartSummary)
    def update(request: Request, item_id: UUID, payload: CartItemInput):
        return mutate(request, "update", payload, item_id)

    @routes.delete("/cart/items/{item_id}", response_model=CartSummary)
    def remove(request: Request, item_id: UUID, payload: CartVersion):
        return mutate(request, "remove", payload, item_id)

    @routes.get("/pickup-slots", response_model=list[PickupSlot])
    def pickup(request: Request):
        with engine().begin() as db:
            scope, config = authorize(db, request)
            return LocalCommerce(db, scope, config).pickup()

    @routes.put("/cart/pickup", response_model=CartSummary)
    def select_pickup(request: Request, payload: SelectPickup):
        return mutate(request, "pickup", payload)

    @routes.post("/checkout/prepare", response_model=CheckoutQuote)
    def prepare(request: Request, payload: PrepareQuote):
        with engine().begin() as db:
            scope, config = authorize(db, request, write=True)
            return LocalCommerce(db, scope, config).prepare(payload.expected_version)

    @routes.post("/checkout/confirm", response_model=SimulatedReceipt)
    def confirm(request: Request, payload: ConfirmQuote, idempotency_key: UUID = Header()):
        rejected = None
        with engine().begin() as db:
            scope, config = authorize(db, request, write=True)
            execute(db, "SELECT pg_advisory_xact_lock_shared(hashtextextended(:key, 0))",
                    key=f'commerce-catalogue/{scope["tenant"]}')
            commerce.lock_session(db, scope)
            execute(db, """INSERT INTO simulated_checkout_starts (tenant, session_id, quote_id)
                SELECT tenant, session_id, id FROM checkout_quotes WHERE tenant = :tenant
                AND session_id = :session AND id = :quote ON CONFLICT DO NOTHING""",
                **scope, quote=payload.quote_id)
            try:
                with db.begin_nested():
                    return LocalCommerce(db, scope, config).confirm(payload.quote_id, idempotency_key)
            except HTTPException as exc:
                commerce.audit(db, scope, "confirm", "rejected")
                rejected = exc
        raise rejected

    @routes.get("/orders", response_model=list[SimulatedReceipt])
    def list_orders(request: Request):
        with engine().begin() as db:
            scope, config = authorize(db, request)
            return LocalCommerce(db, scope, config).orders()

    @routes.get("/orders/{order_id}", response_model=SimulatedReceipt)
    def get_order(request: Request, order_id: UUID):
        with engine().begin() as db:
            scope, config = authorize(db, request)
            receipts = LocalCommerce(db, scope, config).orders(order_id)
            if not receipts:
                raise HTTPException(404, "Order not found.")
            return receipts[0]

    return routes
