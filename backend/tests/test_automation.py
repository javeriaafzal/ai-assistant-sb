import os
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from uuid import UUID

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine

from app import automation_worker as worker
from app.main import app
from app.owner_auth import owner_subject

ACTOR = UUID("4c02e3e3-3e87-47e1-b33a-1a189ba306f8")
BASE = "/v1/owner/businesses/little-bakery"


def test_briefing_schedule_dst_and_bounded_late_recovery():
    first = datetime(2026, 11, 1, 5, 30, tzinfo=UTC)
    assert [str(day) for day in worker.due_dates(first, "America/Toronto", "01:30")] == ["2026-11-01"]
    assert list(worker.due_dates(first + timedelta(hours=1), "America/Toronto", "01:30"))
    spring = datetime(2026, 3, 8, 7, 30, tzinfo=UTC)
    assert list(worker.due_dates(spring, "America/Toronto", "02:30"))
    assert not list(worker.due_dates(spring - timedelta(minutes=1), "America/Toronto", "02:30"))
    assert not list(worker.due_dates(first + timedelta(hours=7), "America/Toronto", "01:30"))


@pytest.mark.skipif(not os.getenv("AUTOMATION_TEST_DATABASE_URL"), reason="Separate automation role required")
def test_worker_stock_episodes_briefing_capture_and_inbox(monkeypatch):
    worker_engine = create_engine(os.environ["AUTOMATION_TEST_DATABASE_URL"], hide_parameters=True)
    monkeypatch.setattr(worker, "engine", lambda: worker_engine)
    app.dependency_overrides[owner_subject] = lambda: ACTOR
    try:
        with TestClient(app) as client:
            rules = client.get(BASE + "/automation-rules").json()
            rules["settings"].update({"low_stock": True, "capture_email": True, "timezone": "UTC",
                                      "overdue_pickups": True, "open_escalations": True,
                                      "briefing": True, "briefing_at": datetime.now(UTC).strftime("%H:%M")})
            assert client.put(BASE + "/automation-rules", json=rules).status_code == 200
            assert client.put(BASE + "/automation-rules", json=rules).status_code == 409
            conversation = BASE + "/assistant/conversations"
            messages = conversation + "/" + client.post(conversation).json()["id"] + "/messages"

            def change(quantity):
                answer = client.post(messages, json={"message": f"Set stock for vanilla-mini to {quantity}"})
                assert answer.status_code == 200, answer.text
                proposal = answer.json()["proposal_id"]
                if proposal:
                    result = client.post(BASE + f"/proposals/{proposal}/approve")
                    assert result.json()["status"] == "approved"

            def alerts():
                response = client.get(BASE + "/notifications")
                assert response.status_code == 200
                return response.json()

            change(12)
            change(1)
            worker.cycle(datetime.now(UTC))
            change(2)
            worker.cycle(datetime.now(UTC))
            stock = [item for item in alerts() if item["content"].get("sku") == "vanilla-mini"]
            assert len(stock) == 1 and stock[0]["delivery"] == "captured"
            change(12)
            worker.cycle(datetime.now(UTC))
            change(1)
            worker.cycle(datetime.now(UTC))
            assert sum(item["content"].get("sku") == "vanilla-mini" for item in alerts()) == 2
            change(12)
            assert client.post(BASE + "/automation/briefing/test").status_code == 202
            if os.getenv("RUN_CONCURRENCY_TESTS"):
                with ThreadPoolExecutor(max_workers=2) as workers:
                    list(workers.map(worker.cycle, [datetime.now(UTC)] * 2))
            worker.cycle(datetime.now(UTC))
            worker.cycle(datetime.now(UTC))
            items = alerts()
            assert sum(item["kind"] == "briefing" for item in items) == 1
            assert sum(item["kind"] == "test" for item in items) == 1
            identifier = items[0]["id"]
            foreign = "/v1/owner/businesses/cedar-cloth/notifications"
            assert client.get(foreign).json() == []
            assert client.post(foreign + f"/{identifier}/acknowledge").status_code == 404
            assert client.post(BASE + f"/notifications/{identifier}/acknowledge").status_code == 200
            assert next(item for item in alerts() if item["id"] == identifier)["acknowledged_at"]
    finally:
        app.dependency_overrides.pop(owner_subject, None)
        worker_engine.dispose()


@pytest.mark.skipif(not os.getenv("AUTOMATION_TEST_DATABASE_URL"), reason="Separate automation role required")
def test_capture_retries_and_preserves_in_app_briefing(monkeypatch):
    worker_engine = create_engine(os.environ["AUTOMATION_TEST_DATABASE_URL"], hide_parameters=True)
    monkeypatch.setattr(worker, "engine", lambda: worker_engine)
    original = worker.capture

    def unavailable(db, job, rules, actor):
        if job["tenant"] == "cedar-cloth":
            raise OSError("Injected local capture failure")
        return original(db, job, rules, actor)

    monkeypatch.setattr(worker, "capture", unavailable)
    app.dependency_overrides[owner_subject] = lambda: ACTOR
    try:
        with TestClient(app) as client:
            base = "/v1/owner/businesses/cedar-cloth"
            rules = client.get(base + "/automation-rules").json()
            rules["settings"]["capture_email"] = True
            assert client.put(base + "/automation-rules", json=rules).status_code == 200
            assert client.post(base + "/automation/briefing/test").status_code == 202
            now = datetime.now(UTC)
            worker.cycle(now)
            notices = client.get(base + "/notifications").json()
            assert len(notices) == 1 and notices[0]["delivery"] == "pending"
            for minutes in (2, 5, 10):
                while worker.run_one(now + timedelta(minutes=minutes)):
                    pass
            notices = client.get(base + "/notifications").json()
            assert len(notices) == 1 and notices[0]["delivery"] == "failed"
    finally:
        app.dependency_overrides.pop(owner_subject, None)
        worker_engine.dispose()
