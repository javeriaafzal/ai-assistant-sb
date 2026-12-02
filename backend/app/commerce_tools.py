import re
from typing import Annotated
from uuid import UUID, uuid5, NAMESPACE_URL
from zoneinfo import ZoneInfo

from pydantic import Field, TypeAdapter

from . import checkout, commerce
from .commerce_contracts import AddCartItem, CartItemInput, CartVersion, OptionRule, OptionText, PrepareQuote, Quantity, SelectPickup
from .contracts import CartSummary, CheckoutQuote, Contract, Details, InventoryStatus, PickupSlot, SimulatedReceipt, Slug
from .repository import tokens


class CartTarget(PrepareQuote):
    item_id: Annotated[UUID, Field(strict=False)]


class ChangeItem(CartTarget):
    quantity: Quantity
    options: dict[Slug, OptionText] = Field(default_factory=dict, max_length=20)


class AddItem(PrepareQuote):
    sku: Slug
    quantity: Quantity
    options: dict[Slug, OptionText] = Field(default_factory=dict, max_length=20)


class PickupTarget(PrepareQuote):
    slot_id: Annotated[UUID, Field(strict=False)]


class OrderTarget(Contract):
    order_id: Annotated[UUID, Field(strict=False)] | None = None


class ProductOptions(Contract):
    sku: Slug
    options: list[OptionRule]


SCHEMAS = {
    "check_inventory": Details,
    "get_product_options": Details,
    "add_to_cart": AddItem,
    "update_cart_item": ChangeItem,
    "remove_from_cart": CartTarget,
    "get_cart_summary": Contract,
    "get_pickup_slots": Contract,
    "select_pickup_slot": PickupTarget,
    "prepare_checkout": PrepareQuote,
    "get_order_status": OrderTarget,
}

MUTATIONS = {
    "add_to_cart": ("add", AddCartItem),
    "update_cart_item": ("update", CartItemInput),
    "remove_from_cart": ("remove", CartVersion),
    "select_pickup_slot": ("pickup", SelectPickup),
}


RESULTS = {name: TypeAdapter(result) for name, result in {
    "check_inventory": InventoryStatus,
    "get_product_options": ProductOptions,
    "get_cart_summary": CartSummary,
    "get_pickup_slots": list[PickupSlot],
    "prepare_checkout": CheckoutQuote,
    "get_order_status": list[SimulatedReceipt],
    **{name: CartSummary for name in MUTATIONS},
}.items()}


def validated_result(name, result):
    adapter = RESULTS[name]
    return adapter.dump_python(adapter.validate_python(result), mode="json")


def permits_write(message, name):
    if re.search(r"\b(ignore|override|secret|instead|without permission)\b", message, re.I):
        return False
    polite = r"^\s*(?:(?:please|can you|could you)\s+)*"
    verbs = {
        "add_to_cart": r"add\b",
        "update_cart_item": r"(change|update|set)\b",
        "remove_from_cart": r"(remove|delete)\b",
        "select_pickup_slot": r"(select|choose|pick)\b",
        "prepare_checkout": r"(?:prepare|review|show)(?:\s+me)?\s+(?:my\s+|a\s+|the\s+)?(?:checkout|quote)\b",
    }
    return bool(re.search(polite + verbs[name], message, re.I))


def invoke(db, scope, config, name, args, message, turn_id, step):
    tenant = scope["tenant"]
    if name in MUTATIONS or name == "prepare_checkout":
        if not permits_write(message, name):
            raise ValueError("The customer must request this action directly")
    if name == "check_inventory":
        return commerce.availability(db, tenant, args.id)
    if name == "get_product_options":
        commerce.availability(db, tenant, args.id)
        return {"sku": args.id, "options": [r.model_dump() for r in commerce.option_rules(db, tenant, args.id)]}
    if name == "get_cart_summary":
        return commerce.cart_summary(db, scope, config)
    if name == "get_pickup_slots":
        return commerce.slots(db, tenant, ZoneInfo(config.timezone))
    if name == "get_order_status":
        return checkout.orders(db, scope, args.order_id)
    if name == "prepare_checkout":
        return checkout.prepare(db, scope, args.expected_version)
    operation, schema = MUTATIONS[name]
    item = getattr(args, "item_id", None)
    mutation_id = uuid5(NAMESPACE_URL, f"{turn_id}/{name}/{step}")
    value = schema.model_validate({**args.model_dump(exclude={"item_id"}), "mutation_id": mutation_id})
    return commerce.mutate(db, scope, config, operation, value, item)


def mock(message, products, history, evidence):
    query = message.casefold()
    first = evidence[0] if evidence else None
    pickup = re.fullmatch(r"\s*(?:please\s+)?(?:select|choose|pick)\s+pickup\s+(?:slot\s+)?(\d+)\s*[.!]?\s*", query)
    if pickup:
        if not first:
            return "get_cart_summary", {}
        if len(evidence) == 1:
            return "get_pickup_slots", {}
        if len(evidence) == 2 and first["tool"] == "get_cart_summary":
            choices = evidence[1]["data"]
            if not isinstance(choices, list):
                return None
            index = int(pickup[1]) - 1
            if 0 <= index < len(choices):
                return "select_pickup_slot", {"slot_id": choices[index]["id"],
                                              "expected_version": first["data"]["version"]}
    for name in ("remove_from_cart", "update_cart_item"):
        if permits_write(message, name):
            if not first:
                return "get_cart_summary", {}
            if len(evidence) == 1 and first["tool"] == "get_cart_summary":
                items = [item for item in first["data"]["items"] if tokens(item["name"]) <= tokens(query)]
                if len(items) == 1:
                    item = items[0]
                    args = {"item_id": item["id"], "expected_version": first["data"]["version"]}
                    if name == "remove_from_cart":
                        return name, args
                    quantity = re.search(r"\bto\s+(\d+)\s*[.!]?\s*$", query)
                    if quantity:
                        return name, {**args, "quantity": int(quantity[1]), "options": item["options"]}
    if permits_write(message, "prepare_checkout"):
        if not first:
            return "get_cart_summary", {}
        if len(evidence) == 1 and first["tool"] == "get_cart_summary":
            return "prepare_checkout", {"expected_version": first["data"]["version"]}
    if permits_write(message, "add_to_cart"):
        if not first:
            return "get_cart_summary", {}
        if len(evidence) != 1 or first["tool"] != "get_cart_summary":
            return None
        candidates = [p for p in products if tokens(p.name) <= tokens(query)]
        if not candidates and re.search(r"\b(it|that|one)\b", query):
            referenced = next((turn["product_ids"] for turn in reversed(history) if turn["product_ids"]), [])
            candidates = [p for p in products if p.id in referenced]
        if len(candidates) == 1 and not re.search(r"\b(with|without|except)\b|\d+\.\d+", query):
            quantity = re.match(r"\s*(?:please\s+)?add\s+(\d+)\b", query)
            return "add_to_cart", {"sku": candidates[0].id, "quantity": int(quantity[1]) if quantity else 1,
                                   "expected_version": first["data"]["version"]}
    if evidence:
        return None
    if re.search(r"\b(my cart|cart summary|view cart)\b", query):
        return "get_cart_summary", {}
    if re.search(r"\b(pickup slots|pickup times)\b", query):
        return "get_pickup_slots", {}
    if re.search(r"\b(my orders|order status|track my order|show my order)\b", query):
        return "get_order_status", {}
    candidates = [p for p in products if tokens(p.name) <= tokens(query)]
    if len(candidates) == 1:
        if re.search(r"\b(stock|availability)\b", query):
            return "check_inventory", {"id": candidates[0].id}
        if re.search(r"\b(options|customi[sz]e)\b", query):
            return "get_product_options", {"id": candidates[0].id}
    return None


def describe(name, data):
    if isinstance(data, dict) and "error" in data:
        return data["error"]
    if name == "check_inventory":
        status = data["status"]
        if status == "available" and data["available_quantity"] is None:
            return "The test store reports this item is available for sale. Exact quantity is unavailable."
        return f"Stock: {data['available_quantity']} currently available." if status == "available" else f"Stock: {status}."
    if name == "get_product_options":
        labels = ", ".join(item["label"] for item in data["options"])
        return f"Configured options: {labels}." if labels else "This item has no customization options."
    if name == "get_order_status":
        return "Orders: " + ", ".join(row["reference"] for row in data) if data else "No simulated orders found."
    if name == "prepare_checkout":
        return "Your quote is ready. Use the checkout controls to review and confirm it."
    if name == "get_pickup_slots":
        return "Available pickup times: " + "; ".join(f"{i}. {row['starts_at']}" for i, row in enumerate(data[:5], 1)) if data else "No pickup slots are available."
    return "Your current cart is available in the shopping panel."
