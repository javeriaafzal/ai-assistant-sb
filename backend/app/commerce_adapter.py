"""Typed boundaries for commerce and the pre-existing standalone implementation."""
from dataclasses import dataclass
from typing import Protocol
from uuid import UUID
from zoneinfo import ZoneInfo

from sqlalchemy.engine import Connection

from . import checkout, commerce
from .commerce_contracts import (
    AddCartItem,
    CartItemInput,
    CartVersion,
    CommerceConfig,
    SelectPickup,
)
from .contracts import (
    CartSummary,
    CheckoutQuote,
    InventoryStatus,
    PickupSlot,
    Product,
    SimulatedReceipt,
)
from .repository import catalogue
from .shopify_test import customer_products, shopify_selected


class CatalogueAdapter(Protocol):
    def products(self) -> list[Product]: ...
    def availability(self, sku: str) -> InventoryStatus: ...


class CommerceAdapter(CatalogueAdapter, Protocol):
    def cart(self) -> CartSummary: ...


@dataclass(frozen=True)
class LocalCommerce:
    db: Connection
    scope: dict
    config: CommerceConfig

    def products(self) -> list[Product]:
        return catalogue(self.db, self.scope["tenant"])

    def availability(self, sku: str) -> InventoryStatus:
        return InventoryStatus.model_validate(commerce.availability(self.db, self.scope["tenant"], sku))

    def options(self, sku: str):
        return commerce.option_rules(self.db, self.scope["tenant"], sku)

    def cart(self) -> CartSummary:
        return CartSummary.model_validate(commerce.cart_summary(self.db, self.scope, self.config))

    def mutate(self, operation: str, payload: AddCartItem | CartItemInput | CartVersion | SelectPickup,
               item_id: UUID | None = None) -> CartSummary:
        return CartSummary.model_validate(commerce.mutate(self.db, self.scope, self.config, operation, payload, item_id))

    def pickup(self) -> list[PickupSlot]:
        return [PickupSlot.model_validate(row) for row in
                commerce.slots(self.db, self.scope["tenant"], ZoneInfo(self.config.timezone))]

    def prepare(self, version: int) -> CheckoutQuote:
        return CheckoutQuote.model_validate(checkout.prepare(self.db, self.scope, version))

    def confirm(self, quote_id: UUID, key: UUID) -> SimulatedReceipt:
        return SimulatedReceipt.model_validate(checkout.confirm(self.db, self.scope, quote_id, key))

    def orders(self, order_id: UUID | None = None) -> list[SimulatedReceipt]:
        return [SimulatedReceipt.model_validate(row) for row in checkout.orders(self.db, self.scope, order_id)]


@dataclass(frozen=True)
class RemoteCatalogue:
    offers: list[Product]

    def products(self) -> list[Product]:
        return self.offers

    def availability(self, sku: str) -> InventoryStatus:
        product = next((item for item in self.offers if item.id == sku), None)
        available = product.attributes["available_for_sale"] if product else None
        status = "available" if available else ("unavailable" if available is False else "unknown")
        return InventoryStatus(sku=sku, status=status, available_quantity=None)


def uses_remote_catalogue(tenant: str) -> bool:
    return shopify_selected(tenant)


def remote_catalogue(tenant: str) -> CatalogueAdapter:
    return RemoteCatalogue(customer_products(tenant))
