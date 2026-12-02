import os
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from test_database import session

from app.main import app
from app.owner_auth import owner_subject

pytestmark = pytest.mark.skipif(not os.getenv("RUN_OWNER_DEMO_TESTS"), reason="Requires isolated seeded demo owner")
DEMO = UUID("4c02e3e3-3e87-47e1-b33a-1a189ba306f8")
BAKERY = "/v1/owner/businesses/little-bakery/assistant/conversations"
CLOTH = "/v1/owner/businesses/cedar-cloth/assistant/conversations"


def test_two_scoped_businesses_and_customer_denial(monkeypatch):
    monkeypatch.setenv("COMMERCE_ENABLED", "1")
    with TestClient(app) as client:
        customer = session(client, "little-bakery", 5173)
        assert client.post(BAKERY, headers=customer).status_code == 401
        result = client.post("/v1/cart/items", headers=customer, json={
            "sku": "lemon-celebration", "quantity": 1, "expected_version": 0, "mutation_id": str(uuid4())})
        assert result.status_code == 200, result.text
        slots = client.get("/v1/pickup-slots", headers=customer).json()
        assert client.put("/v1/cart/pickup", headers=customer, json={
            "slot_id": slots[0]["id"], "expected_version": 1, "mutation_id": str(uuid4())}).status_code == 200
        quote = client.post("/v1/checkout/prepare", headers=customer, json={"expected_version": 2}).json()
        receipt = client.post("/v1/checkout/confirm", headers={**customer, "Idempotency-Key": str(uuid4())},
                              json={"quote_id": quote["id"]})
        assert receipt.status_code == 200, receipt.text
        order = receipt.json()
        try:
            app.dependency_overrides[owner_subject] = lambda: DEMO
            create = client.post(BAKERY)
            assert create.status_code == 201, create.text
            bakery = BAKERY + "/" + create.json()["id"]
            assert client.get(CLOTH + "/" + create.json()["id"]).status_code == 404
            result = client.post(bakery + "/messages", json={"message": "Show order " + order["id"]})
            assert result.status_code == 200, result.text
            assert result.json()["cards"][0]["rows"][0]["reference"] == order["reference"]
            result = client.post(bakery + "/messages", json={"message": "What are my popular products?"})
            assert result.status_code == 200, result.text
            assert any(row["sku"] == "lemon-celebration" for row in result.json()["cards"][0]["rows"])
            clothing = CLOTH + "/" + client.post(CLOTH).json()["id"]
            result = client.post(clothing + "/messages", json={"message": "Show order " + order["id"]})
            assert result.status_code == 200 and result.json()["cards"][0]["rows"] == []
            result = client.post(clothing + "/messages", json={"message": "Show inventory"})
            assert result.status_code == 200
            assert "linen-shirt" in {row["sku"] for row in result.json()["cards"][0]["rows"]}
            assert len(client.get(bakery).json()) == 4
            command = "Mark order " + order["id"]
            invalid = client.post(bakery + "/messages", json={"message": command + " collected"})
            assert invalid.json()["proposal_id"] is None
            for state in ("ready", "collected"):
                asked = client.post(bakery + "/messages", json={"message": command + " " + state})
                proposal = asked.json()["proposal_id"]
                assert proposal
                approval = client.post(f"/v1/owner/businesses/little-bakery/proposals/{proposal}/approve")
                assert approval.json()["status"] == "approved"
            details = client.post(bakery + "/messages", json={"message": "Show order " + order["id"]})
            assert details.json()["cards"][0]["rows"][0]["fulfillment"] == "collected"
            assert details.json()["cards"][0]["rows"][0]["status"] == "confirmed_simulated"
            assert client.post(bakery + "/archive").status_code == 200
            assert client.get(bakery).status_code == 404
            app.dependency_overrides[owner_subject] = uuid4
            assert client.get(BAKERY).status_code == 404
        finally:
            app.dependency_overrides.pop(owner_subject, None)
