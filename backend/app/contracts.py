from typing import Annotated, Literal
from urllib.parse import urlsplit
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

Slug = Annotated[str, Field(pattern=r"^[a-z0-9][a-z0-9-]{0,63}$")]
Question = Annotated[str, Field(min_length=1, max_length=1200)]
Attribute = str | int | bool
ToolName = Literal["search_products", "get_product_details", "search_knowledge_base", "get_business_info"]


class Contract(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, strict=True)


def origin_of(value: str) -> str:
    parsed = urlsplit(value)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname or parsed.username is not None:
        raise ValueError("Expected an HTTP origin")
    return f"{parsed.scheme}://{parsed.netloc}"


class Business(Contract):
    support_enabled: bool = False
    assistant_tone: Literal['friendly', 'formal', 'concise'] = 'friendly'
    name: str
    agent_name: str
    welcome: str
    brand_color: Annotated[str, Field(pattern=r"^#[0-9a-fA-F]{6}$")]
    suggested_questions: list[Question]
    contact: str
    hours: str
    allowed_origins: list[str]
    enabled_tools: list[ToolName]

    @field_validator("allowed_origins")
    @classmethod
    def validate_origins(cls, origins):
        if not origins or any(origin_of(o) != o or " " in o or "*" in o or ";" in o for o in origins):
            raise ValueError("Expected explicit HTTP origins")
        return origins


class Product(Contract):
    id: Slug
    name: str
    category: str
    active: bool = True
    price_minor: Annotated[int, Field(ge=0)]
    currency: Literal["CAD"] = "CAD"
    attributes: dict[str, Attribute]
    url: str
    ingredients: list[str] | None = None
    cross_contact: str | None = None

    @field_validator("url")
    @classmethod
    def validate_url(cls, value):
        origin_of(value)
        return value


class Source(Contract):
    label: str
    content: str


class SessionInput(Contract):
    public_id: Slug
    embed_origin: str


class ChatInput(Contract):
    turn_id: Annotated[UUID, Field(strict=False)] | None = None
    message: Question


class ProductSearch(Contract):
    query: str = ""
    category: str | None = None
    max_price_minor: Annotated[int, Field(ge=0)] | None = None
    attributes: dict[str, Attribute] = Field(default_factory=dict)
    minimum_attributes: dict[str, int] = Field(default_factory=dict)
    limit: Annotated[int, Field(ge=1, le=10)] = 5


class Details(Contract):
    id: Slug


class KnowledgeSearch(Contract):
    question: Question
    limit: Annotated[int, Field(ge=1, le=5)] = 2


class BusinessInfo(Contract):
    fields: list[Literal["name", "hours", "contact"]] = Field(min_length=1, max_length=3)


class InventoryStatus(Contract):
    sku: Slug
    status: Literal["available", "unavailable", "unknown"]
    available_quantity: int | None


class CartLine(Contract):
    id: str
    sku: Slug
    name: str
    quantity: int
    options: dict[str, str]
    unit_minor: int | None
    line_minor: int | None


class CartSummary(Contract):
    id: str | None
    version: int
    pickup_slot_id: str | None
    items: list[CartLine]
    currency: Literal["CAD"]
    subtotal_minor: int
    tax_minor: int
    fee_minor: int
    total_minor: int | None


class PickupWindow(Contract):
    starts_at: str
    ends_at: str


class PickupSlot(PickupWindow):
    id: str
    version: int


class CheckoutQuote(Contract):
    id: str
    expires_at: str
    cart: CartSummary
    pickup: PickupWindow


class SimulatedReceipt(Contract):
    id: str
    reference: str
    status: Literal["confirmed_simulated"]
    created_at: str
    cart: CartSummary
    pickup: PickupWindow


class ChatReply(Contract):
    checkout_quote: CheckoutQuote | None = None
    message: str
    product_cards: list[Product] = Field(default_factory=list)
    sources: list[str] = Field(default_factory=list)
    suggested_questions: list[str]
    run_id: str
