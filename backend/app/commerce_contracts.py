from typing import Annotated, Literal
from uuid import UUID
from zoneinfo import ZoneInfo

from pydantic import Field, field_validator, model_validator

from .contracts import Contract, Slug

Amount = Annotated[int, Field(ge=0, le=100_000_000)]
OptionText = Annotated[str, Field(min_length=1, max_length=120)]
Quantity = Annotated[int, Field(ge=1, le=99)]


class CommerceConfig(Contract):
    enabled_tools: list[Literal["check_inventory", "get_product_options", "add_to_cart",
                                "update_cart_item", "remove_from_cart", "get_cart_summary",
                                "get_pickup_slots", "select_pickup_slot", "prepare_checkout",
                                "get_order_status"]] = Field(default_factory=list, max_length=10)
    enabled: bool = False
    timezone: str = "UTC"
    demo_tax_minor: Amount = 0
    demo_fee_minor: Amount = 0

    @field_validator("timezone")
    @classmethod
    def valid_timezone(cls, value):
        try:
            ZoneInfo(value)
        except (KeyError, ValueError) as exc:
            raise ValueError("Expected an IANA timezone") from exc
        return value


class OptionRule(Contract):
    key: Slug
    label: OptionText
    kind: Literal["choice", "text"]
    choices: dict[OptionText, Amount] = Field(default_factory=dict, max_length=30)
    max_length: Annotated[int, Field(ge=1, le=120)] | None = None
    surcharge_minor: Amount = 0
    required: bool = False

    @model_validator(mode="after")
    def valid_kind(self):
        if self.kind == "choice" and (not self.choices or self.max_length is not None or self.surcharge_minor):
            raise ValueError("Choice options require a configured selection and per-choice price")
        if self.kind == "text" and (self.choices or self.max_length is None):
            raise ValueError("Text options require a maximum length")
        return self


class StockSeed(Contract):
    sku: Slug
    quantity: Annotated[int, Field(ge=0, le=10_000)]
    options: list[OptionRule] = Field(default_factory=list, max_length=20)


class PickupSeed(Contract):
    weekdays: list[Annotated[int, Field(ge=0, le=6)]] = Field(min_length=1, max_length=7)
    local_hour: Annotated[int, Field(ge=0, le=23)]
    capacity: Quantity
    duration_minutes: Annotated[int, Field(ge=15, le=120)] = 60


class CommerceSeed(Contract):
    config: CommerceConfig
    inventory: list[StockSeed] = Field(min_length=1)
    pickup: list[PickupSeed] = Field(min_length=1)


class CartVersion(Contract):
    expected_version: Annotated[int, Field(ge=0)]
    mutation_id: Annotated[UUID, Field(strict=False)]


class CartItemInput(CartVersion):
    quantity: Quantity
    options: dict[Slug, OptionText] = Field(default_factory=dict, max_length=20)


class AddCartItem(CartItemInput):
    sku: Slug


class SelectPickup(CartVersion):
    slot_id: Annotated[UUID, Field(strict=False)]

class PrepareQuote(Contract):
    expected_version: Annotated[int, Field(ge=0)]


class ConfirmQuote(Contract):
    quote_id: Annotated[UUID, Field(strict=False)]
