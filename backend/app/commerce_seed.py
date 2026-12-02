from datetime import UTC, datetime, time, timedelta
from uuid import uuid4
from zoneinfo import ZoneInfo

from .commerce_contracts import CommerceSeed
from .db import execute


def seed_commerce(db, dataset, path):
    tenant = dataset.public_id
    if not path.exists():
        execute(db, "DELETE FROM commerce_settings WHERE tenant = :tenant", tenant=tenant)
        return
    seed = CommerceSeed.model_validate_json(path.read_text(encoding="utf-8"))
    variants = {item.id for item in dataset.variants}
    catalogue_ids = {item.id for item in dataset.products} | variants
    if len(catalogue_ids) != len(dataset.products) + len(dataset.variants):
        raise ValueError("Product and variant IDs must be unique within the tenant")
    stock_ids = {stock.sku for stock in seed.inventory}
    if len(stock_ids) != len(seed.inventory) or not stock_ids <= catalogue_ids:
        raise ValueError("Invalid or duplicate commerce stock IDs")
    execute(db, """INSERT INTO commerce_settings (tenant, config) VALUES (:tenant, CAST(:config AS jsonb))
        ON CONFLICT (tenant) DO UPDATE SET config = EXCLUDED.config""",
        tenant=tenant, config=seed.config.model_dump_json())
    execute(db, "DELETE FROM product_options WHERE tenant = :tenant", tenant=tenant)
    execute(db, "UPDATE inventory SET active = false WHERE tenant = :tenant", tenant=tenant)
    execute(db, "UPDATE pickup_slots SET active = false WHERE tenant = :tenant AND starts_at > clock_timestamp()",
            tenant=tenant)
    for stock in seed.inventory:
        if len({rule.key for rule in stock.options}) != len(stock.options):
            raise ValueError("Duplicate option keys")
        execute(db, """INSERT INTO inventory (tenant, sku, product_id, variant_id, available_quantity)
            VALUES (:tenant, :sku, :product, :variant, :quantity) ON CONFLICT (tenant, sku) DO UPDATE SET active = true""",
            tenant=tenant, sku=stock.sku, product=None if stock.sku in variants else stock.sku,
            variant=stock.sku if stock.sku in variants else None, quantity=stock.quantity)
        for option in stock.options:
            execute(db, """INSERT INTO product_options (tenant, sku, option_key, rule)
                VALUES (:tenant, :sku, :key, CAST(:rule AS jsonb))""",
                tenant=tenant, sku=stock.sku, key=option.key, rule=option.model_dump_json())
    zone = ZoneInfo(seed.config.timezone)
    today = datetime.now(zone).date()
    for offset in range(1, 15):
        day = today + timedelta(days=offset)
        for rule in seed.pickup:
            if day.weekday() in rule.weekdays:
                start = datetime.combine(day, time(rule.local_hour), tzinfo=zone).astimezone(UTC)
                execute(db, """INSERT INTO pickup_slots (tenant, id, starts_at, ends_at, capacity)
                    VALUES (:tenant, :id, :start, :end, :capacity) ON CONFLICT (tenant, starts_at) DO UPDATE SET active = true,
                      ends_at = EXCLUDED.ends_at, capacity = greatest(EXCLUDED.capacity, pickup_slots.used_capacity),
                      version = pickup_slots.version + CASE WHEN pickup_slots.ends_at <> EXCLUDED.ends_at
                        OR pickup_slots.capacity <> greatest(EXCLUDED.capacity, pickup_slots.used_capacity)
                        THEN 1 ELSE 0 END""",
                    tenant=tenant, id=uuid4(), start=start, end=start + timedelta(minutes=rule.duration_minutes),
                    capacity=rule.capacity)
