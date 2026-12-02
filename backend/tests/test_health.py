from contextlib import nullcontext
from types import SimpleNamespace

from fastapi.testclient import TestClient
from app import main


def test_health(monkeypatch):
    monkeypatch.setattr(main, "engine", lambda: SimpleNamespace(connect=lambda: nullcontext(None)))
    monkeypatch.setattr(main, "execute", lambda *args: None)
    response = TestClient(main.app).get("/health")
    assert response.json() == {"status": "ok"}
    assert response.headers["X-Request-ID"]
