import os
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.main import app

pytestmark = pytest.mark.skipif(not os.getenv("RUN_DB_TESTS"), reason="Requires migrated, seeded pgvector")


def session(client, tenant, port):
    response = client.post("/v1/sessions", json={"public_id": tenant, "embed_origin": f"http://localhost:{port}"})
    assert response.status_code == 201
    return {"X-Business": tenant, "Authorization": "Bearer " + response.json()["token"]}


def test_widget_cart_and_authorization():
    with TestClient(app) as client:
        bakery = session(client, "little-bakery", 5173)
        other = session(client, "little-bakery", 5173)
        clothing = session(client, "cedar-cloth", 5174)
        cart = client.get("/v1/cart", headers=bakery)
        assert cart.status_code == 200
        add = {"sku": "lemon-celebration", "quantity": 1, "expected_version": 0, "mutation_id": str(uuid4())}
        assert client.post("/v1/cart/items", headers=clothing, json=add).status_code == 404
        assert client.post("/v1/cart/items", headers=bakery, json={**add, "quantity": -1}).status_code == 400
        response = client.post("/v1/cart/items", headers=bakery, json=add)
        assert response.status_code == 200, response.text
        item = response.json()["items"][0]["id"]
        assert client.get("/v1/cart", headers=other).json()["items"] == []
        assert client.request("DELETE", f"/v1/cart/items/{item}", headers=other, json={
            "expected_version": 0, "mutation_id": str(uuid4()),
        }).status_code == 404
        slots = client.get("/v1/pickup-slots", headers=bakery).json()
        response = client.put("/v1/cart/pickup", headers=bakery, json={
            "slot_id": slots[0]["id"], "expected_version": 1, "mutation_id": str(uuid4()),
        })
        assert response.status_code == 200, response.text
        response = client.post("/v1/checkout/prepare", headers=bakery, json={"expected_version": 2})
        assert response.status_code == 200, response.text
        quote = response.json()["id"]
        assert client.get("/v1/orders", headers=bakery).json() == []
        assert client.post("/v1/checkout/confirm", headers={**other, "Idempotency-Key": str(uuid4())},
                           json={"quote_id": quote}).status_code == 409
        assert client.post("/v1/checkout/confirm", headers=bakery, json={"quote_id": quote}).status_code == 400


def test_disabled_commerce_does_not_disable_phase_one(monkeypatch):
    monkeypatch.setenv("COMMERCE_ENABLED", "0")
    with TestClient(app) as client:
        headers = session(client, "little-bakery", 5173)
        assert client.get("/v1/cart", headers=headers).status_code == 403
        result = client.post("/v1/chat", headers=headers, json={"message": "What are your hours?"})
        assert result.status_code == 200
        assert "Hours:" in result.json()["message"]
