"""Shopify Storefront test connector. Writes have no automatic retry."""
import os
import re
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from typing import Annotated
from urllib.parse import urlsplit
from uuid import UUID

import httpx
from fastapi import HTTPException
from pydantic import Field

from .contracts import Contract, Product

API_VERSION = "2026-10"
VARIANT = r"^gid://shopify/ProductVariant/[0-9]+$"
CATALOGUE = """query Catalogue($query: String) {
  products(first: 12, query: $query) { nodes { title handle variants(first: 12) {
    nodes { id title availableForSale price { amount currencyCode } }
  } } }
}"""
CART = """mutation CreateCart($input: CartInput!) {
  cartCreate(input: $input) {
    cart { id checkoutUrl totalQuantity cost { totalAmount { amount currencyCode } } }
    userErrors { code }
  }
}"""


READ_CART = """query ReadCart($id: ID!) { cart(id: $id) {
  id checkoutUrl totalQuantity cost { totalAmount { amount currencyCode } }
} }"""


class Offer(Contract):
    handle: Annotated[str, Field(pattern=r"^[a-z0-9][a-z0-9-]{0,254}$")]
    variant_id: Annotated[str, Field(pattern=VARIANT)]
    name: str
    available: bool
    price_minor: int
    currency: str


class CartLine(Contract):
    merchandise_id: Annotated[str, Field(pattern=VARIANT)]
    quantity: Annotated[int, Field(ge=1, le=99)]


class CreateCart(Contract):
    lines: Annotated[list[CartLine], Field(min_length=1, max_length=20)]
    operation_id: Annotated[UUID, Field(strict=False)]


class ExternalCart(Contract):
    id: str
    checkout_url: str
    total_quantity: int
    total_minor: int
    currency: str


def unavailable():
    return HTTPException(503, "Shopify test commerce is unavailable.")


def money(data):
    amount = data["amount"]
    if not isinstance(amount, str) or len(amount) > 20 or not re.fullmatch(r"[0-9]+(?:\.[0-9]{1,2})?", amount):
        raise ValueError("Unsupported amount")
    number = Decimal(amount)
    currency = data["currencyCode"]
    if currency != "CAD":
        raise ValueError("Expected CAD test store")
    return int(number * 100), currency


@dataclass(frozen=True)
class ShopifyTest:
    shop: str
    token: str

    def query(self, document, variables):
        if not re.fullmatch(r"[a-z0-9][a-z0-9-]*\.myshopify\.com", self.shop) or not self.token:
            raise unavailable()
        try:
            response = httpx.post(f"https://{self.shop}/api/{API_VERSION}/graphql.json",
                                  headers={"Shopify-Storefront-Private-Token": self.token},
                                  json={"query": document, "variables": variables}, timeout=6,
                                  trust_env=False, follow_redirects=False)
            if response.status_code == 429:
                raise HTTPException(429, "Shopify test store rate limit reached.")
            response.raise_for_status()
            result = response.json()
            if result.get("errors") or not isinstance(result.get("data"), dict):
                raise unavailable()
            return result["data"]
        except (httpx.HTTPError, ValueError, AttributeError):
            raise unavailable() from None

    def products(self, query: str = "") -> list[Offer]:
        result = self.query(CATALOGUE, {"query": query.strip() or None})
        try:
            values = []
            for product in result["products"]["nodes"]:
                for variant in product["variants"]["nodes"]:
                    price, currency = money(variant["price"])
                    label = product["title"] if variant["title"] == "Default Title" else f'{product["title"]} ({variant["title"]})'
                    values.append(Offer(handle=product["handle"], variant_id=variant["id"], name=label, available=variant["availableForSale"],
                                        price_minor=price, currency=currency))
            return values
        except (ValueError, KeyError, TypeError, InvalidOperation):
            raise unavailable() from None

    def create_cart(self, lines: list[CartLine]) -> ExternalCart:
        result = self.query(CART, {"input": {"lines": [
            {"merchandiseId": row.merchandise_id, "quantity": row.quantity} for row in lines
        ]}})
        try:
            payload = result["cartCreate"]
            if payload["userErrors"]:
                raise HTTPException(409, "Shopify rejected the cart. Review availability and quantities.")
            cart = payload["cart"]
            if cart["totalQuantity"] != sum(row.quantity for row in lines):
                raise HTTPException(409, "Shopify changed the cart quantities. Review the cart.")
            return self.parse_cart(cart)
        except (ValueError, KeyError, TypeError, InvalidOperation):
            raise unavailable() from None

    def read_cart(self, identifier: str) -> ExternalCart:
        result = self.query(READ_CART, {"id": identifier})
        if not result.get("cart"):
            raise HTTPException(409, "The Shopify test cart is no longer available.")
        return self.parse_cart(result["cart"])

    def parse_cart(self, cart) -> ExternalCart:
        try:
            url = urlsplit(cart["checkoutUrl"])
            if url.scheme != "https" or url.hostname != self.shop or url.username or url.password or url.port:
                raise ValueError("Unapproved checkout host")
            total, currency = money(cart["cost"]["totalAmount"])
            return ExternalCart(id=cart["id"], checkout_url=cart["checkoutUrl"],
                                total_quantity=cart["totalQuantity"], total_minor=total, currency=currency)
        except (ValueError, KeyError, TypeError, InvalidOperation):
            raise unavailable() from None


def shopify_selected(tenant):
    return bool(tenant and tenant == os.getenv("SHOPIFY_TEST_TENANT"))


def connector(tenant):
    if not shopify_selected(tenant):
        raise HTTPException(404, "Shopify test commerce is not configured for this business.")
    if os.getenv("SHOPIFY_TEST_STORE_CONFIRMED") != "1":
        raise unavailable()
    return ShopifyTest(os.getenv("SHOPIFY_TEST_SHOP", ""), os.getenv("SHOPIFY_TEST_STOREFRONT_TOKEN", ""))


def customer_products(tenant):
    shop = connector(tenant)
    return [Product(id="shopify-" + row.variant_id.rsplit("/", 1)[1], name=row.name,
                    category="shopify", price_minor=row.price_minor, currency=row.currency,
                    attributes={"available_for_sale": row.available}, url=f"https://{shop.shop}/products/{row.handle}")
            for row in shop.products()]
