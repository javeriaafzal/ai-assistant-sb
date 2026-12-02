import base64
import json
import os
import time
from uuid import uuid4

import pytest
from app import owner_auth
from app.main import app
from app.owner_auth import owner_subject
from fastapi.testclient import TestClient


def token(subject, **changes):
    claims = {"sub": str(subject), "iss": "http://localhost:54321/auth/v1",
              "aud": "authenticated", "exp": int(time.time() + 300), **changes}
    data = base64.urlsafe_b64encode(json.dumps(claims).encode()).decode().rstrip("=")
    return "header." + data + ".signature"


def test_provider_verification_and_claims(monkeypatch):
    import httpx

    subject = uuid4()
    endpoint = "http://localhost:54321/auth/v1"
    monkeypatch.setenv("OWNER_AUTH_URL", endpoint)
    monkeypatch.setenv("OWNER_AUTH_ISSUER", endpoint)
    monkeypatch.setenv("OWNER_AUTH_PUBLIC_KEY", "test-only")

    valid_token = token(subject)

    def user(url, **options):
        assert url == endpoint + "/user"
        status = 200 if options["headers"]["Authorization"] == "Bearer " + valid_token else 401
        return httpx.Response(status, json={"id": str(subject), "email_confirmed_at": "verified"})

    monkeypatch.setattr(owner_auth.httpx, "get", user)
    from types import SimpleNamespace

    from fastapi import HTTPException

    request = lambda value: SimpleNamespace(headers={"Authorization": "Bearer " + value})
    assert owner_subject(request(valid_token)) == subject
    for invalid in ("opaque", token(subject, exp=1), token(subject, aud="service_role"), token(uuid4())):
        with pytest.raises(HTTPException) as error:
            owner_subject(request(invalid))
        assert error.value.status_code == 401


@pytest.mark.skipif(not os.getenv("RUN_DB_TESTS"), reason="Requires migrated PostgreSQL")
def test_private_business_and_owner_memberships():
    from pathlib import Path

    seed_path = Path(__file__).resolve().parents[2] / "seed" / "bakery" / "business.json"
    config = json.loads(seed_path.read_text(encoding="utf-8"))["config"]
    tenant = "owner-" + uuid4().hex
    first, second = uuid4(), uuid4()
    with TestClient(app) as client:
        assert client.get("/v1/owner/businesses", headers={"Authorization": "Bearer " + "x" * 43}).status_code == 401
        try:
            app.dependency_overrides[owner_subject] = lambda: first
            response = client.post("/v1/owner/businesses", json={"public_id": tenant, "config": config})
            assert response.status_code == 201, response.text
            assert client.get("/v1/owner/businesses").json() == [
                {"public_id": tenant, "name": config["name"], "published": False}]
            assert client.get(f"/v1/businesses/{tenant}/widget-config").status_code == 404
            app.dependency_overrides[owner_subject] = lambda: second
            assert client.get("/v1/owner/businesses").json() == []
        finally:
            app.dependency_overrides.pop(owner_subject, None)


@pytest.mark.skipif(not os.getenv("RUN_DB_TESTS"), reason="Requires migrated PostgreSQL")
def test_draft_publish_import_and_revert():
    from pathlib import Path

    file = Path(__file__).resolve().parents[2] / "seed" / "bakery" / "business.json"
    config = json.loads(file.read_text(encoding="utf-8"))["config"]
    origin = config["allowed_origins"][0]
    tenant = "owner-" + uuid4().hex
    subject = uuid4()
    root = f"/v1/owner/businesses/{tenant}"
    config_url = f"/v1/businesses/{tenant}/widget-config"
    try:
        app.dependency_overrides[owner_subject] = lambda: subject
        with TestClient(app) as client:
            assert client.post("/v1/owner/businesses", json={"public_id": tenant, "config": config}).status_code == 201
            assert client.post(root + "/imports", json={"kind": "txt", "source": "Workshop policy",
                "content": "Workshops require booking in advance. Bring a pencil."}).json()["status"] == "review"
            staged = {"kind": "csv", "source": "catalogue", "content":
                      f"id,name,category,price_minor,currency,url\npencil,Red Pencil,stationery,300,CAD,{origin}/pencil"}
            proposed = client.post(root + "/imports", json=staged).json()
            assert proposed["status"] == "review", proposed
            assert client.post(root + "/imports", json=staged).json()["id"] == proposed["id"]
            job = root + "/imports/" + proposed["id"]
            app.dependency_overrides[owner_subject] = uuid4
            assert client.get(job).status_code == 404
            assert client.post(job + "/approve").status_code == 404
            app.dependency_overrides[owner_subject] = lambda: subject
            approved = client.post(job + "/approve")
            assert approved.status_code == 200 and approved.json()["status"] == "approved", approved.text
            knowledge = next(item for item in client.get(root + "/imports").json() if item["kind"] == "txt")
            assert client.post(root + "/imports/" + knowledge["id"] + "/approve").status_code == 200
            assert client.get(config_url).status_code == 404
            first = client.post(root + "/publish", json={"expected_version": 0})
            assert first.status_code == 200, first.text
            draft = client.get(root + "/config").json()["draft"]
            draft["config"]["welcome"] = "A different greeting"
            assert client.patch(root + "/config", json={**draft, "expected_version": 0}).status_code == 200
            assert client.get(config_url).json()["welcome"] == config["welcome"]
            assert client.post(root + "/publish", json={"expected_version": 0}).status_code == 409
            assert client.post(root + "/publish", json={"expected_version": 1}).status_code == 200
            assert client.get(config_url).json()["welcome"] == "A different greeting"
            assert client.post(root + "/revert", json=first.json()).status_code == 200
            assert client.get(config_url).json()["welcome"] == config["welcome"]
            assert "widget-v1.js" in client.get(root + "/embed").json()["snippet"]
            session = client.post("/v1/sessions", json={"public_id": tenant, "embed_origin": origin}).json()
            headers = {"X-Business": tenant, "Authorization": "Bearer " + session["token"]}
            assert [item["id"] for item in client.get("/v1/products", headers=headers).json()] == ["pencil"]
            reply = client.post("/v1/chat", headers=headers, json={"message": "Workshop booking policy?"}).json()
            assert "Workshop policy" in reply["sources"]
            assert client.delete(root + "/imports/" + knowledge["id"]).status_code == 200
            reply = client.post("/v1/chat", headers=headers, json={"message": "Workshop booking policy?"}).json()
            assert "Workshop policy" not in reply["sources"]
            assert client.delete(job).status_code == 200
            assert client.get("/v1/products", headers=headers).json() == []
    finally:
        app.dependency_overrides.pop(owner_subject, None)
