from datetime import datetime
from zoneinfo import ZoneInfo

import pytest
from openai import OpenAIError
from pydantic import ValidationError

from app import business_agent as agent
from app import business_reads as reads


def ctx(tenant="example-business"):
    zone = ZoneInfo("America/Toronto")
    return reads.Context(tenant, zone, datetime(2026, 11, 2, 13, tzinfo=zone))


def test_yesterday_uses_local_calendar_and_dst():
    context = ctx()
    start, end = reads.window(context, "yesterday")
    assert start.isoformat() == "2026-11-01T00:00:00-04:00"
    assert end.isoformat() == "2026-11-02T00:00:00-05:00"
    assert end.timestamp() - start.timestamp() == 25 * 3600


def test_planner_is_typed_and_read_only():
    with pytest.raises(ValidationError):
        agent.Plan.model_validate({"calls": [{"tool": "adjust_inventory"}]})
    with pytest.raises(ValidationError):
        agent.Plan.model_validate({"calls": [{"tool": "sales", "args": {"tenant": "another"}}]})
    plan = agent.mock_plan("Yesterday's simulated sales", [])
    assert plan.calls[0].args.period == "yesterday"
    assert plan.calls[0].args.mode == "simulated"
    followup = agent.mock_plan("What about today?", plan.calls)
    assert followup.calls[0].tool == "sales" and followup.calls[0].args.period == "today"


def test_fallback_rechecks_authority_and_does_not_query_unsupported_external(monkeypatch):
    monkeypatch.setattr(agent, "AI_MODE", "openai")
    monkeypatch.setenv("SHOPIFY_TEST_TENANT", "external-demo")

    def fail(*_):
        raise OpenAIError("unavailable")

    monkeypatch.setattr(agent, "hosted_plan", fail)
    checks = []
    reply = agent.run(None, ctx("external-demo"), "What were yesterday's sales?", [], lambda: checks.append(True))
    assert checks == [True]
    assert reply.planner == "fallback"
    assert reply.cards[0].availability == "unavailable"
    assert reply.cards[0].rows == []


def test_sales_modes_are_separate_and_absent_mode_is_known_zero(monkeypatch):
    monkeypatch.setattr(reads, "sales_window", lambda *_: [
        {"status": "confirmed_simulated", "currency": "CAD", "orders": 2, "total_minor": 7400}
    ])
    result = reads.sales(None, ctx(), reads.ReadArgs(period="yesterday"))
    assert result.period["from"].endswith("-04:00")
    assert [(row["mode"], row["orders"], row["total_minor"]) for row in result.rows] == [
        ("simulated", 2, 7400), ("stripe_test", 0, 0)]
