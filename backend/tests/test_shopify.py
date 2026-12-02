import httpx
import pytest
from app.shopify_test import CartLine, ShopifyTest, connector, money
from fastapi import HTTPException


def test_catalogue_and_authoritative_handoff(monkeypatch):
    from app import shopify_test

    shop = ShopifyTest("sample-store.myshopify.com", "fixture")
    variant = "gid://shopify/ProductVariant/42"
    def fake(url, **args):
        assert url == "https://sample-store.myshopify.com/api/2026-10/graphql.json"
        assert args["follow_redirects"] is False
        assert args["headers"]["Shopify-Storefront-Private-Token"] == "fixture"
        variables = args["json"]["variables"]
        if "query" in variables:
            assert variables["query"] == "notebook"
            return httpx.Response(200, request=httpx.Request("POST", url), json={"data": {"products": {"nodes": [
                {"title": "Notebook", "handle": "notebook", "variants": {"nodes": [{"id": variant, "title": "Default Title",
                "availableForSale": True, "price": {"amount": "12.35", "currencyCode": "CAD"}}]}}
            ]}}})
        assert variables["input"]["lines"] == [{"merchandiseId": variant, "quantity": 2}]
        return httpx.Response(200, request=httpx.Request("POST", url), json={"data": {"cartCreate": {
            "userErrors": [], "cart": {"id": "remote-id", "totalQuantity": 2,
            "checkoutUrl": "https://sample-store.myshopify.com/checkouts/fixture",
            "cost": {"totalAmount": {"amount": "24.70", "currencyCode": "CAD"}}}}}})

    monkeypatch.setattr(shopify_test.httpx, "post", fake)
    assert shop.products("notebook")[0].price_minor == 1235
    assert shop.create_cart([CartLine(merchandise_id=variant, quantity=2)]).total_minor == 2470


def test_test_store_is_opt_in_and_tenant_bound(monkeypatch):
    monkeypatch.setenv("SHOPIFY_TEST_TENANT", "external-demo")
    monkeypatch.delenv("SHOPIFY_TEST_STORE_CONFIRMED", raising=False)
    with pytest.raises(HTTPException) as other:
        connector("little-bakery")
    assert other.value.status_code == 404
    with pytest.raises(HTTPException) as missing:
        connector("external-demo")
    assert missing.value.status_code == 503
    with pytest.raises(ValueError):
        money({"amount": "0.123", "currencyCode": "CAD"})


def test_reject_untrusted_checkout_domain():
    shop = ShopifyTest("sample-store.myshopify.com", "fixture")
    with pytest.raises(HTTPException) as error:
        shop.parse_cart({"checkoutUrl": "https://sample-store.myshopify.com.example/checkouts/fixture"})
    assert error.value.status_code == 503


def test_customer_agent_uses_external_catalogue_capabilities(monkeypatch):
    from pathlib import Path

    from app import agent
    from app.commerce_adapter import RemoteCatalogue
    from app.contracts import Product
    from app.seed import Seed

    data = Seed.model_validate_json((Path(__file__).resolve().parents[2] /
        "seed" / "bakery" / "business.json").read_text(encoding="utf-8"))
    external = Product(id="shopify-42", name="Notebook", category="notebook", price_minor=1235,
                       attributes={"available_for_sale": True}, url="https://sample-store.myshopify.com/products/notebook")
    monkeypatch.setenv("SHOPIFY_TEST_TENANT", data.public_id)
    monkeypatch.setattr(agent, "remote_catalogue", lambda _: RemoteCatalogue([external]))
    monkeypatch.setattr(agent, "AI_MODE", "mock")
    reply, status, _, _ = agent.run_agent(None, data.public_id, data.config, "Find a notebook", [], "test")
    assert status == "ok" and reply.product_cards == [external]
    reply, status, trace, _ = agent.run_agent(None, data.public_id, data.config, "Notebook stock", [], "test")
    assert status == "ok" and "Exact quantity is unavailable" in reply.message
    assert trace[0][0] == "check_inventory"
