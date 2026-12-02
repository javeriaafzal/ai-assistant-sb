import os
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo

import pytest
from fastapi import HTTPException

from app import checkout, commerce
from app.repository import catalogue
from app.commerce_contracts import AddCartItem, SelectPickup
from app.db import engine, execute, set_tenant

pytestmark = pytest.mark.skipif(not os.getenv("RUN_DB_TESTS"), reason="Requires migrated, seeded pgvector")
TENANT = "little-bakery"
SKU = "chocolate-layer"


def new_scope(db):
    set_tenant(db, TENANT)
    session = uuid4()
    scope = {"tenant": TENANT, "session": session}
    execute(db, """INSERT INTO conversations (tenant, id, digest, origin)
        VALUES (:tenant, :session, :digest, 'http://localhost:5173')""", **scope, digest=session.hex)
    commerce.configure_scope(db, session)
    return scope


def quote_for(db, scope, quantity=1, slot=None, sku=SKU):
    config = commerce.settings(db, TENANT)
    if slot is None:
        slot = commerce.slots(db, TENANT, ZoneInfo(config.timezone))[0]["id"]
    commerce.mutate(db, scope, config, "add", AddCartItem(
        sku=sku, quantity=quantity, expected_version=0, mutation_id=uuid4()))
    commerce.mutate(db, scope, config, "pickup", SelectPickup(
        slot_id=UUID(slot), expected_version=1, mutation_id=uuid4()))
    return UUID(checkout.prepare(db, scope, 2)["id"])


def test_confirmation_and_retries():
    with engine().begin() as db:
        scope = new_scope(db)
        quote = quote_for(db, scope)
        key = uuid4()
        stock = commerce.availability(db, TENANT, SKU)["available_quantity"]
        receipt = checkout.confirm(db, scope, quote, key)
        assert receipt["status"] == "confirmed_simulated" and receipt["cart"]["total_minor"] == 7200
        assert checkout.confirm(db, scope, quote, key) == receipt
        assert checkout.orders(db, scope, UUID(receipt["id"])) == [receipt]
        assert commerce.open_cart(db, scope) is None
        assert commerce.availability(db, TENANT, SKU)["available_quantity"] == stock - 1
        with pytest.raises(HTTPException) as conflict:
            checkout.confirm(db, scope, uuid4(), key)
        assert conflict.value.status_code == 409
        other = new_scope(db)
        assert checkout.orders(db, other, UUID(receipt["id"])) == []
        with pytest.raises(HTTPException):
            checkout.confirm(db, other, quote, uuid4())
        db.rollback()


def test_changed_cart_and_partial_failure(monkeypatch):
    with engine().begin() as db:
        scope = new_scope(db)
        quote = quote_for(db, scope)
        stock = commerce.availability(db, TENANT, SKU)["available_quantity"]
        real_audit = checkout.audit

        def fail(db, scope, operation, outcome):
            if operation == "confirm":
                execute(db, "SELECT 1/0")
            real_audit(db, scope, operation, outcome)

        from sqlalchemy.exc import DBAPIError
        monkeypatch.setattr(checkout, "audit", fail)
        with pytest.raises(DBAPIError), db.begin_nested():
            checkout.confirm(db, scope, quote, uuid4())
        assert commerce.availability(db, TENANT, SKU)["available_quantity"] == stock
        assert checkout.orders(db, scope) == []
        assert commerce.open_cart(db, scope)["version"] == 2
        config = commerce.settings(db, TENANT)
        commerce.mutate(db, scope, config, "add", AddCartItem(
            sku="vanilla-mini", quantity=1, expected_version=2, mutation_id=uuid4()))
        with pytest.raises(HTTPException) as stale:
            checkout.confirm(db, scope, quote, uuid4())
        assert stale.value.status_code == 409
        db.rollback()


def test_quote_rejects_changed_price_and_stock(monkeypatch):
    with engine().begin() as db:
        scope = new_scope(db)
        quote = quote_for(db, scope)
        original = catalogue(db, TENANT)
        with monkeypatch.context() as patch:
            changed = [p.model_copy(update={"price_minor": p.price_minor + 5}) if p.id == SKU else p for p in original]
            patch.setattr(commerce, "catalogue", lambda *_: changed)
            with pytest.raises(HTTPException) as price:
                checkout.confirm(db, scope, quote, uuid4())
            assert price.value.status_code == 409
        execute(db, """UPDATE inventory SET version = version + 1
            WHERE tenant = :tenant AND sku = :sku""", tenant=TENANT, sku=SKU)
        with pytest.raises(HTTPException) as stock:
            checkout.confirm(db, scope, quote, uuid4())
        assert stock.value.status_code == 409
        assert checkout.orders(db, scope) == []
        db.rollback()


native_only = pytest.mark.skipif(not os.getenv("RUN_CONCURRENCY_TESTS"),
                                 reason="Requires native PostgreSQL on a disposable seeded database")


def concurrent_confirm(pairs):
    ready = Barrier(2)

    def submit(pair):
        scope, quote, key = pair
        try:
            with engine().begin() as db:
                set_tenant(db, TENANT)
                commerce.configure_scope(db, scope["session"])
                ready.wait(timeout=10)
                receipt = checkout.confirm(db, scope, quote, key)
            return 200, receipt
        except HTTPException as error:
            return error.status_code, None

    with ThreadPoolExecutor(max_workers=2) as pool:
        return list(pool.map(submit, pairs))


@native_only
def test_two_customers_compete_for_remaining_stock():
    pairs = []
    with engine().begin() as db:
        a = new_scope(db)
        quantity = commerce.availability(db, TENANT, SKU)["available_quantity"]
        assert 0 < quantity <= 99
        pairs.append((a, quote_for(db, a, quantity), uuid4()))
        b = new_scope(db)
        pairs.append((b, quote_for(db, b, quantity), uuid4()))
    assert sorted(status for status, _ in concurrent_confirm(pairs)) == [200, 409]
    with engine().begin() as db:
        set_tenant(db, TENANT)
        assert commerce.availability(db, TENANT, SKU)["available_quantity"] == 0


@native_only
def test_parallel_retries_create_one_order():
    sku = "vanilla-mini"
    with engine().begin() as db:
        scope = new_scope(db)
        before = commerce.availability(db, TENANT, sku)["available_quantity"]
        quote = quote_for(db, scope, sku=sku)
    pair = (scope, quote, uuid4())
    results = concurrent_confirm([pair, pair])
    assert results[0] == results[1] and results[0][0] == 200
    with engine().begin() as db:
        set_tenant(db, TENANT)
        commerce.configure_scope(db, scope["session"])
        assert len(checkout.orders(db, scope)) == 1
        assert commerce.availability(db, TENANT, sku)["available_quantity"] == before - 1


@native_only
def test_customers_compete_for_last_pickup_space():
    pairs = []
    with engine().begin() as db:
        set_tenant(db, TENANT)
        config = commerce.settings(db, TENANT)
        slot = commerce.slots(db, TENANT, ZoneInfo(config.timezone))[-1]["id"]
        execute(db, """UPDATE pickup_slots SET used_capacity = capacity - 1, version = version + 1
            WHERE tenant = :tenant AND id = :slot""", tenant=TENANT, slot=slot)
        for sku in ("vanilla-mini", "almond-croissant"):
            scope = new_scope(db)
            pairs.append((scope, quote_for(db, scope, sku=sku, slot=slot), uuid4()))
    assert sorted(status for status, _ in concurrent_confirm(pairs)) == [200, 409]
    with engine().begin() as db:
        set_tenant(db, TENANT)
        capacity = execute(db, "SELECT used_capacity, capacity FROM pickup_slots WHERE tenant = :tenant AND id = :slot",
                           tenant=TENANT, slot=slot).one()
        assert capacity.used_capacity == capacity.capacity
