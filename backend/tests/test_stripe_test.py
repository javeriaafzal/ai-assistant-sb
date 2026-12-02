import hashlib
import hmac
import json
import os
from uuid import uuid4

import pytest
from app import checkout, commerce, stripe_checkout, stripe_test
from app.db import engine
from fastapi import HTTPException
from test_checkout import SKU, TENANT, new_scope, quote_for


def signature(payload, secret="whsec_fixture", at=12345):
    material = str(at).encode() + b"." + payload
    return f"t={at},v1=" + hmac.new(secret.encode(), material, hashlib.sha256).hexdigest()


def test_stripe_validates_signature_mode_and_timestamp(monkeypatch):
    payload = json.dumps({"id": "evt_fixture", "livemode": False}).encode()
    assert stripe_test.verify_event(payload, signature(payload), "whsec_fixture", now=12345)["id"] == "evt_fixture"
    for body, header, now in [(payload + b" ", signature(payload), 12345),
                              (payload, signature(payload), 13000),
                              (b'{"id":"evt_live","livemode":true}', signature(b'{"id":"evt_live","livemode":true}'), 12345)]:
        with pytest.raises(HTTPException) as error:
            stripe_test.verify_event(body, header, "whsec_fixture", now=now)
        assert error.value.status_code == 400
    monkeypatch.setenv("STRIPE_TEST_KEY", "sk_live_fixture")
    monkeypatch.setenv("STRIPE_TEST_WEBHOOK_SECRET", "whsec_fixture")
    with pytest.raises(HTTPException):
        stripe_test.credentials()


@pytest.mark.skipif(not os.getenv("RUN_DB_TESTS"), reason="Requires migrated pgvector database")
@pytest.mark.parametrize("terminal", ["paid", "expired", "wrong_amount"])
def test_reserve_and_reconcile_exactly_once(terminal):
    with engine().begin() as db:
        scope = new_scope(db)
        quote = quote_for(db, scope)
        stock = commerce.availability(db, TENANT, SKU)["available_quantity"]
        key = uuid4()
        row = stripe_checkout.reserve(db, scope, quote, key, "http://localhost:5173")
        assert stripe_checkout.reserve(db, scope, quote, key, "http://localhost:5173")["id"] == row["id"]
        assert commerce.availability(db, TENANT, SKU)["available_quantity"] == stock - 1
        with pytest.raises(HTTPException):
            checkout.confirm(db, scope, quote, uuid4())
        provider = {"id": "cs_test_fixture" + terminal, "livemode": False, "mode": "payment",
                    "client_reference_id": str(row["id"]), "metadata": {"attempt_id": str(row["id"])},
                    "currency": "cad", "amount_total": 7200,
                    "expires_at": int(row["expires_at"].timestamp()), "url": "https://checkout.stripe.com/test"}
        assert stripe_checkout.attach(db, scope, row["id"], provider)["status"] == "payment_pending"
        provider.update(status="expired" if terminal == "expired" else "complete",
                        payment_status="unpaid" if terminal == "expired" else "paid")
        if terminal == "wrong_amount":
            provider["amount_total"] = 1
        first = stripe_checkout.reconcile(db, scope, row["id"], provider, "evt_fixture")
        assert stripe_checkout.reconcile(db, scope, row["id"], provider, "evt_fixture") == first
        states = {"paid": "confirmed_test", "expired": "expired", "wrong_amount": "reconciliation_required"}
        assert first["status"] == states[terminal]
        assert bool(first["receipt"]) == (terminal == "paid")
        assert checkout.orders(db, scope) == []
        expected = stock if terminal == "expired" else stock - 1
        assert commerce.availability(db, TENANT, SKU)["available_quantity"] == expected
        db.rollback()


@pytest.mark.skipif(not os.getenv("RUN_DB_TESTS"), reason="Requires migrated pgvector database")
def test_signed_webhook_confirms_one_owned_test_order(monkeypatch):
    import time

    from app.main import app
    from fastapi.testclient import TestClient
    from test_database import session

    monkeypatch.setenv("STRIPE_TEST_TENANT", TENANT)
    monkeypatch.setenv("STRIPE_TEST_KEY", "sk_test_fixture")
    monkeypatch.setenv("STRIPE_TEST_WEBHOOK_SECRET", "whsec_fixture")
    monkeypatch.setenv("COMMERCE_ENABLED", "1")
    current = {}
    creates = []

    def fake(method, path, data=None, attempt=None):
        assert method == "POST" and path == ""
        creates.append(attempt)
        current.update(id="cs_test_signed_fixture", livemode=False, mode="payment",
                       client_reference_id=str(attempt), metadata={"attempt_id": str(attempt)},
                       currency="cad", amount_total=int(data["line_items[0][price_data][unit_amount]"]),
                       expires_at=int(data["expires_at"]), url="https://checkout.stripe.com/fixture",
                       status="open", payment_status="unpaid")
        return current.copy()

    monkeypatch.setattr(stripe_test, "request", fake)
    monkeypatch.setattr(stripe_test, "retrieve", lambda _: current.copy())
    with TestClient(app) as client:
        headers = session(client, TENANT, 5173)
        another = session(client, TENANT, 5173)
        cart = client.post("/v1/cart/items", headers=headers, json={
            "sku": "vanilla-mini", "quantity": 1, "expected_version": 0, "mutation_id": str(uuid4())
        })
        assert cart.status_code == 200, cart.text
        slot = client.get("/v1/pickup-slots", headers=headers).json()[-1]["id"]
        assert client.put("/v1/cart/pickup", headers=headers, json={
            "slot_id": slot, "expected_version": 1, "mutation_id": str(uuid4())
        }).status_code == 200
        quote = client.post("/v1/checkout/prepare", headers=headers, json={"expected_version": 2}).json()
        idem = {**headers, "Idempotency-Key": str(uuid4())}
        first = client.post("/v1/checkout/start", headers=idem, json={"quote_id": quote["id"]})
        assert first.status_code == 200, first.text
        attempt = first.json()
        assert attempt["status"] == "payment_pending" and attempt["receipt"] is None
        assert client.post("/v1/checkout/start", headers=idem, json={"quote_id": quote["id"]}).json() == attempt
        assert len(creates) == 1
        path = "/v1/checkout/" + attempt["id"]
        assert client.get(path, headers=another).status_code == 404
        current.update(status="complete", payment_status="paid")
        body = json.dumps({"id": "evt_signed_fixture", "livemode": False, "type": "checkout.session.completed",
                           "data": {"object": current}}).encode()
        assert client.post("/v1/webhooks/stripe", content=body, headers={"Stripe-Signature": "bad"}).status_code == 400
        assert client.get(path, headers=headers).json()["receipt"] is None
        signed = {"Stripe-Signature": signature(body, at=int(time.time()))}
        for _ in range(2):
            response = client.post("/v1/webhooks/stripe", content=body, headers=signed)
            assert response.status_code == 200, response.text
        read = client.get(path, headers=headers).json()
        assert read["status"] == "confirmed_test" and read["receipt"]["reference"].startswith("TEST-")
        assert client.get("/v1/orders", headers=headers).json() == []


@pytest.mark.skipif(not os.getenv("RUN_DB_TESTS") or not os.getenv("RUN_CONCURRENCY_TESTS"),
                    reason="Requires native PostgreSQL on a disposable seeded database")
def test_parallel_stripe_reservations_cannot_oversell():
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier

    from app.db import set_tenant

    sku = "almond-croissant"
    pairs = []
    with engine().begin() as db:
        set_tenant(db, TENANT)
        quantity = commerce.availability(db, TENANT, sku)["available_quantity"]
        assert 0 < quantity <= 99
        for _ in range(2):
            scope = new_scope(db)
            pairs.append((scope, quote_for(db, scope, quantity, sku=sku)))
    ready = Barrier(2)

    def start(pair):
        scope, quote = pair
        try:
            with engine().begin() as db:
                set_tenant(db, TENANT)
                commerce.configure_scope(db, scope["session"])
                ready.wait(timeout=10)
                stripe_checkout.reserve(db, scope, quote, uuid4(), "http://localhost:5173")
            return 200
        except HTTPException as failure:
            return failure.status_code

    with ThreadPoolExecutor(max_workers=2) as workers:
        assert sorted(workers.map(start, pairs)) == [200, 409]
    with engine().begin() as db:
        set_tenant(db, TENANT)
        assert commerce.availability(db, TENANT, sku)["available_quantity"] == 0
