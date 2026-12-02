import os
from hashlib import sha256
from json import dumps
from uuid import uuid4

from fastapi import HTTPException

from .commerce_contracts import CommerceConfig, OptionRule
from .db import execute
from .repository import catalogue
from .shopify_test import shopify_selected


def configure_scope(db, session):
    execute(db, "SELECT set_config('assistant.session', :id, true)", id=str(session))


def settings(db, tenant):
    value = execute(db, "SELECT config FROM commerce_settings WHERE tenant = :tenant", tenant=tenant).scalar()
    config = CommerceConfig.model_validate(value) if value else CommerceConfig()
    if os.getenv("COMMERCE_ENABLED") != "1" or shopify_selected(tenant):
        return config.model_copy(update={"enabled": False})
    return config


def option_rules(db, tenant, sku):
    return [OptionRule.model_validate(value) for value in execute(db, """SELECT rule FROM product_options
        WHERE tenant = :tenant AND sku = :sku ORDER BY option_key""", tenant=tenant, sku=sku).scalars()]


def option_price(rules, values):
    rules_by_key = {rule.key: rule for rule in rules}
    if values.keys() - rules_by_key.keys():
        raise HTTPException(400, "Unsupported product option.")
    surcharge = 0
    for rule in rules:
        value = values.get(rule.key)
        if value is None:
            if rule.required:
                raise HTTPException(400, "A required option is missing.")
        elif rule.kind == "choice":
            if value not in rule.choices:
                raise HTTPException(400, "Invalid option selection.")
            surcharge += rule.choices[value]
        else:
            if not value or len(value) > rule.max_length:
                raise HTTPException(400, "Invalid option text length.")
            surcharge += rule.surcharge_minor
    return surcharge


def availability(db, tenant, sku):
    if not any(product.id == sku for product in catalogue(db, tenant)):
        raise HTTPException(404, "Product not found.")
    quantity = execute(db, """SELECT available_quantity FROM inventory
        WHERE tenant = :tenant AND sku = :sku AND active""", tenant=tenant, sku=sku).scalar()
    status = "unknown" if quantity is None else ("available" if quantity else "unavailable")
    return {"sku": sku, "status": status, "available_quantity": quantity}


def slots(db, tenant, zone):
    rows = execute(db, """SELECT id, starts_at, ends_at, version FROM pickup_slots
        WHERE tenant = :tenant AND starts_at > clock_timestamp() AND active AND used_capacity < capacity
        ORDER BY starts_at LIMIT 30""", tenant=tenant).mappings()
    return [{"id": str(row["id"]), "starts_at": row["starts_at"].astimezone(zone).isoformat(),
             "ends_at": row["ends_at"].astimezone(zone).isoformat(), "version": row["version"]} for row in rows]


def open_cart(db, scope):
    return execute(db, """SELECT id, version, pickup_slot_id FROM carts
        WHERE tenant = :tenant AND session_id = :session AND status = 'open'""", **scope).mappings().first()


def cart_version(db, scope, cart):
    if cart:
        return cart["version"]
    return execute(db, """SELECT coalesce(max(version), 0) FROM carts
        WHERE tenant = :tenant AND session_id = :session""", **scope).scalar_one()


def cart_summary(db, scope, config):
    cart = open_cart(db, scope)
    lines, subtotal = [], 0
    if cart:
        products = {p.id: p for p in catalogue(db, scope["tenant"])}
        items = execute(db, """SELECT id, sku, quantity, options FROM cart_items
            WHERE tenant = :tenant AND session_id = :session AND cart_id = :cart ORDER BY id""",
            **scope, cart=cart["id"]).mappings()
        for item in items:
            product = products.get(item["sku"])
            unit = None
            if product:
                try:
                    unit = product.price_minor + option_price(option_rules(db, scope["tenant"], product.id), item["options"])
                except HTTPException:
                    pass
            extended = unit * item["quantity"] if unit is not None else None
            subtotal += extended or 0
            lines.append({**item, "id": str(item["id"]), "name": product.name if product else item["sku"],
                          "unit_minor": unit, "line_minor": extended})
    tax = config.demo_tax_minor if lines else 0
    fee = config.demo_fee_minor if lines else 0
    return {"id": str(cart["id"]) if cart else None, "version": cart_version(db, scope, cart),
            "pickup_slot_id": str(cart["pickup_slot_id"]) if cart and cart["pickup_slot_id"] else None,
            "items": lines, "currency": "CAD", "subtotal_minor": subtotal, "tax_minor": tax,
            "fee_minor": fee, "total_minor": subtotal + tax + fee if all(x["line_minor"] is not None for x in lines) else None}


def lock_session(db, scope):
    execute(db, "SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))",
            key=f'{scope["tenant"]}/{scope["session"]}')


def audit(db, scope, operation, outcome):
    execute(db, """INSERT INTO commerce_audit (tenant, session_id, id, operation, outcome)
        VALUES (:tenant, :session, :id, :operation, :outcome)""",
        **scope, id=uuid4(), operation=operation, outcome=outcome)


def mutate(db, scope, config, operation, payload, item_id=None):
    lock_session(db, scope)
    fingerprint = sha256(dumps([payload.model_dump(mode="json"), str(item_id)], sort_keys=True).encode()).hexdigest()
    key = {**scope, "operation": operation, "mutation": payload.mutation_id}
    previous = execute(db, """SELECT fingerprint, result FROM commerce_mutations
        WHERE tenant = :tenant AND session_id = :session AND operation = :operation AND id = :mutation""",
        **key).mappings().first()
    if previous:
        if previous["fingerprint"] != fingerprint:
            raise HTTPException(409, "Mutation ID already used with different input.")
        return previous["result"]
    cart = open_cart(db, scope)
    version = cart_version(db, scope, cart)
    if payload.expected_version != version:
        raise HTTPException(409, "Cart changed. Refresh and try again.")
    if not cart:
        if operation != "add":
            raise HTTPException(404, "Open cart not found.")
        cart_id = uuid4()
        execute(db, "INSERT INTO carts (tenant, session_id, id, version) VALUES (:tenant, :session, :cart, :version)",
                **scope, cart=cart_id, version=version)
    else:
        cart_id = cart["id"]
    fields = {**scope, "cart": cart_id}
    if operation in {"update", "remove"}:
        existing = execute(db, """SELECT sku FROM cart_items WHERE tenant = :tenant AND session_id = :session
            AND cart_id = :cart AND id = :item""", **fields, item=item_id).scalar()
        if existing is None:
            raise HTTPException(404, "Cart item not found.")
    if operation in {"add", "update"}:
        sku = payload.sku if operation == "add" else existing
        stock = availability(db, scope["tenant"], sku)["available_quantity"]
        demand = execute(db, """SELECT coalesce(sum(quantity), 0) FROM cart_items
            WHERE tenant = :tenant AND session_id = :session AND cart_id = :cart AND sku = :sku
              AND id <> :exclude""", **fields, sku=sku, exclude=item_id or uuid4()).scalar()
        if stock is None or stock < demand + payload.quantity:
            raise HTTPException(409, "Requested stock is unavailable.")
        option_price(option_rules(db, scope["tenant"], sku), payload.options)
        item_fields = {"quantity": payload.quantity, "options": dumps(payload.options)}
        if operation == "add":
            execute(db, """INSERT INTO cart_items (tenant, session_id, cart_id, id, sku, quantity, options)
                VALUES (:tenant, :session, :cart, :item, :sku, :quantity, CAST(:options AS jsonb))""",
                **fields, **item_fields, sku=sku, item=uuid4())
        else:
            execute(db, """UPDATE cart_items SET quantity = :quantity, options = CAST(:options AS jsonb)
                WHERE tenant = :tenant AND session_id = :session AND cart_id = :cart AND id = :item""",
                **fields, **item_fields, item=item_id)
    elif operation == "remove":
        execute(db, """DELETE FROM cart_items WHERE tenant = :tenant AND session_id = :session
            AND cart_id = :cart AND id = :item""", **fields, item=item_id)
    else:
        selected = execute(db, """SELECT id FROM pickup_slots WHERE tenant = :tenant AND id = :slot
            AND starts_at > clock_timestamp() AND active AND used_capacity < capacity""",
            tenant=scope["tenant"], slot=payload.slot_id).scalar()
        if selected is None:
            raise HTTPException(409, "Pickup slot is unavailable.")
        execute(db, """UPDATE carts SET pickup_slot_id = :slot WHERE tenant = :tenant
            AND session_id = :session AND id = :cart""", **fields, slot=selected)
    execute(db, """UPDATE carts SET version = version + 1
        WHERE tenant = :tenant AND session_id = :session AND id = :cart""", **fields)
    summary = cart_summary(db, scope, config)
    execute(db, """INSERT INTO commerce_mutations (tenant, session_id, operation, id, fingerprint, result)
        VALUES (:tenant, :session, :operation, :mutation, :fingerprint, CAST(:result AS jsonb))""",
        **key, fingerprint=fingerprint, result=dumps(summary))
    audit(db, scope, operation, "ok")
    return summary
