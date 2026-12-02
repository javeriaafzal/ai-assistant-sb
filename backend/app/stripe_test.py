"""Narrow Stripe Checkout API client for standalone test-mode orders."""
import hashlib
import hmac
import json
import os
import re
import time
from urllib.parse import urlsplit

import httpx
from fastapi import HTTPException

from .shopify_test import shopify_selected

API_VERSION = "2026-11-18.endive"
SESSION_ID = r"cs_test_[a-zA-Z0-9_]+"


def selected(tenant):
    return bool(tenant and tenant == os.getenv("STRIPE_TEST_TENANT") and not shopify_selected(tenant))


def credentials():
    key = os.getenv("STRIPE_TEST_KEY", "")
    secret = os.getenv("STRIPE_TEST_WEBHOOK_SECRET", "")
    if not key.startswith("sk_test_") or not secret.startswith("whsec_"):
        raise HTTPException(503, "Stripe test checkout is unavailable.")
    return key, secret


def request(method, path, data=None, attempt=None):
    key, _ = credentials()
    headers = {"Stripe-Version": API_VERSION}
    if attempt:
        headers["Idempotency-Key"] = "pickup-test-" + str(attempt)
    try:
        response = httpx.request(method, "https://api.stripe.com/v1/checkout/sessions" + path,
                                 auth=(key, ""), headers=headers, data=data,
                                 timeout=8, follow_redirects=False, trust_env=False)
        response.raise_for_status()
        result = response.json()
        if not isinstance(result, dict) or not isinstance(result.get("id"), str):
            raise TypeError
        if not re.fullmatch(SESSION_ID, result["id"]) or result.get("livemode") is not False:
            raise ValueError
        return result
    except (httpx.HTTPError, TypeError, ValueError):
        raise HTTPException(503, "Stripe test checkout is awaiting provider verification.") from None


def retrieve(session_id):
    if not re.fullmatch(SESSION_ID, session_id):
        raise HTTPException(400, "Invalid test Checkout Session.")
    return request("GET", "/" + session_id)


def parameters(attempt, total, expires_at, return_origin):
    return {
        "mode": "payment", "payment_method_types[0]": "card",
        "line_items[0][price_data][currency]": "cad",
        "line_items[0][price_data][unit_amount]": str(total),
        "line_items[0][price_data][product_data][name]": "Test pickup order",
        "line_items[0][quantity]": "1", "expires_at": str(expires_at),
        "client_reference_id": str(attempt), "metadata[attempt_id]": str(attempt),
        "success_url": return_origin + "/", "cancel_url": return_origin + "/",
    }


def hosted_url(value):
    url = urlsplit(value or "")
    if url.scheme != "https" or url.netloc != "checkout.stripe.com":
        raise HTTPException(503, "Stripe test checkout link is unavailable.")
    return value


def verify_event(body, header, secret, *, now=None):
    if len(body) > 262144 or len(header) > 4000:
        raise HTTPException(400, "Invalid Stripe event.")
    try:
        pairs = [item.strip().split("=", 1) for item in header.split(",")]
        timestamps = [value for key, value in pairs if key == "t"]
        signatures = [value for key, value in pairs if key == "v1"]
        if len(timestamps) != 1 or not timestamps[0].isdigit():
            raise ValueError
        timestamp = timestamps[0]
        if abs((time.time() if now is None else now) - int(timestamp)) > 300:
            raise ValueError
        expected = hmac.new(secret.encode(), timestamp.encode() + b"." + body, hashlib.sha256).hexdigest()
        if not any(hmac.compare_digest(signature, expected) for signature in signatures):
            raise ValueError
        event = json.loads(body)
        if event.get("livemode") is not False or event.get("account") is not None:
            raise ValueError
        if not re.fullmatch(r"evt_[a-zA-Z0-9_]+", event["id"]):
            raise ValueError
        return event
    except (KeyError, TypeError, ValueError, AttributeError):
        raise HTTPException(400, "Invalid Stripe event.") from None
