import os
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo

import pytest
from fastapi import HTTPException
from pydantic import ValidationError

from app import commerce
from app.commerce_contracts import AddCartItem, OptionRule, SelectPickup
from app.db import engine, execute, set_tenant


def test_option_pricing_and_validation():
    rules = [
        OptionRule(key="size", label="Size", kind="choice", choices={"Small": 0, "Large": 250}, required=True),
        OptionRule(key="note", label="Note", kind="text", max_length=8, surcharge_minor=175),
    ]
    assert commerce.option_price(rules, {"size": "Large", "note": "Demo"}) == 425
    for values in ({}, {"size": "Other"}, {"size": "Small", "unknown": "x"},
                   {"size": "Small", "note": "too long for rule"}):
        with pytest.raises(HTTPException) as error:
            commerce.option_price(rules, values)
        assert error.value.status_code == 400
    with pytest.raises(ValidationError):
        AddCartItem(sku="cake", quantity=-1, expected_version=0, mutation_id=uuid4())


@pytest.mark.skipif(not os.getenv("RUN_DB_TESTS"), reason="Requires migrated, seeded pgvector and runtime role")
def test_cart_inventory_pickup_and_session_scope():
    tenant = "little-bakery"
    with engine().begin() as db:
        set_tenant(db, tenant)
        sessions = [uuid4(), uuid4()]
        for session in sessions:
            execute(db, """INSERT INTO conversations (tenant, id, digest, origin)
                VALUES (:tenant, :session, :digest, 'http://localhost:5173')""",
                tenant=tenant, session=session, digest=session.hex)
        scope = {"tenant": tenant, "session": sessions[0]}
        commerce.configure_scope(db, sessions[0])
        config = commerce.settings(db, tenant)
        assert config.enabled
        stock = commerce.availability(db, tenant, "chocolate-layer")["available_quantity"]
        payload = AddCartItem(sku="chocolate-layer", quantity=1, options={"inscription": "Demo"},
                              expected_version=0, mutation_id=uuid4())
        cart = commerce.mutate(db, scope, config, "add", payload)
        assert cart["version"] == 1 and cart["total_minor"] == 7500
        assert commerce.mutate(db, scope, config, "add", payload) == cart
        assert commerce.availability(db, tenant, "chocolate-layer")["available_quantity"] == stock
        future = commerce.slots(db, tenant, ZoneInfo(config.timezone))
        assert future
        picked = commerce.mutate(db, scope, config, "pickup", SelectPickup(
            slot_id=UUID(future[0]["id"]), expected_version=1, mutation_id=uuid4()))
        assert picked["pickup_slot_id"] == future[0]["id"] and picked["version"] == 2
        commerce.configure_scope(db, sessions[1])
        assert commerce.open_cart(db, scope) is None
        assert execute(db, "SELECT count(*) FROM cart_items WHERE tenant = :tenant", tenant=tenant).scalar() == 0
        db.rollback()
