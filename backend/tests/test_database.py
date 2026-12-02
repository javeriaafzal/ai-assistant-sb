import os

import pytest
from fastapi.testclient import TestClient

from app.db import engine, execute, set_tenant
from app.main import app

pytestmark = pytest.mark.skipif(not os.getenv("RUN_DB_TESTS"), reason="Requires migrated, seeded pgvector with runtime role")


def session(client, business, port):
    response = client.post("/v1/sessions", json={"public_id": business, "embed_origin": f"http://localhost:{port}"})
    assert response.status_code == 201
    return {"Authorization": "Bearer " + response.json()["token"], "X-Business": business}


def test_scope_and_history():
    with TestClient(app) as client:
        bakery = session(client, "little-bakery", 5173)
        clothing = session(client, "cedar-cloth", 5174)
        fresh = session(client, "little-bakery", 5173)
        denied = client.post("/v1/sessions", json={"public_id": "little-bakery", "embed_origin": "http://localhost:5174"})
        assert denied.status_code == 403
        spoofed = {**bakery, "X-Business": "cedar-cloth"}
        for path in ("/v1/products", "/v1/chat/history"):
            assert client.get(path, headers=spoofed).status_code == 401
        assert client.post("/v1/chat", headers=spoofed, json={"message": "hours"}).status_code == 401
        assert all(p["category"] in {"cake", "pastry"} for p in client.get("/v1/products", headers=bakery).json())
        clothing_products = client.get("/v1/products", headers=clothing).json()
        assert all(p["category"] in {"shirt", "jacket"} for p in clothing_products)
        assert any(p["id"] == "ink-linen-shirt" for p in clothing_products)
        response = client.post("/v1/chat", headers=bakery, json={"message": "When can I pick up my order?"})
        assert response.status_code == 200
        assert "Pickup FAQ" in response.json()["sources"]
        response = client.post("/v1/chat", headers=clothing, json={"message": "What is your return policy?"})
        assert response.status_code == 200
        assert "Return policy" in response.json()["sources"]
        assert len(client.get("/v1/chat/history", headers=bakery).json()) == 2
        assert client.get("/v1/chat/history", headers=fresh).json() == []


def test_rls_directly_with_runtime_role():
    with engine().begin() as db:
        assert execute(db, "SELECT current_user").scalar() == "assistant_runtime"
        assert execute(db, "SELECT count(*) FROM products").scalar() == 0
        set_tenant(db, "little-bakery")
        for table in ("businesses", "products", "knowledge_documents", "knowledge_chunks"):
            scope = "public_id" if table == "businesses" else "tenant"
            rows = set(execute(db, f"SELECT DISTINCT {scope} FROM {table}").scalars())
            assert rows == {"little-bakery"}
