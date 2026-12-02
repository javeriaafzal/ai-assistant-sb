import json
from pathlib import Path

from pydantic import Field

from .commerce_seed import seed_commerce
from .contracts import Business, Contract, Product, Slug, Source, origin_of
from .db import engine, execute
from .embedding import EMBEDDING_MODEL, embed


class Variant(Product):
    product_id: Slug


class Seed(Contract):
    public_id: Slug
    config: Business
    products: list[Product]
    variants: list[Variant] = Field(default_factory=list)
    knowledge: list[Source]


def chunks(content):
    words = content.split()
    for start in range(0, len(words), 120):
        yield " ".join(words[start:start + 120])


def seed(root):
    datasets = [(path, Seed.model_validate_json(path.read_text(encoding="utf-8")))
                for path in sorted(root.glob("*/business.json"))]
    if not datasets:
        raise ValueError("No business seed files")
    for path, dataset in datasets:
        tenant = dataset.public_id
        with engine().begin() as db:
            execute(db, "SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))",
                    key=f"commerce-catalogue/{tenant}")
            execute(db, """INSERT INTO businesses (public_id, configuration) VALUES (:tenant, CAST(:config AS jsonb))
                ON CONFLICT (public_id) DO UPDATE SET configuration = EXCLUDED.configuration""",
                tenant=tenant, config=dataset.config.model_dump_json())
            for table in ("product_variants", "products"):
                ids = [item.id for item in (dataset.variants if table == "product_variants" else dataset.products)]
                execute(db, f"""UPDATE {table} SET data = jsonb_set(data, '{{active}}', 'false')
                    WHERE tenant = :tenant AND NOT (id = ANY(CAST(:ids AS text[])))""", tenant=tenant, ids=ids)
            for table in ("knowledge_chunks", "knowledge_documents"):
                execute(db, f"DELETE FROM {table} WHERE tenant = :tenant", tenant=tenant)
            for product in [*dataset.products, *dataset.variants]:
                if origin_of(product.url) not in dataset.config.allowed_origins:
                    raise ValueError("Product URL outside the business origins")
                if isinstance(product, Variant):
                    execute(db, "INSERT INTO product_variants VALUES (:tenant, :id, :parent, CAST(:data AS jsonb)) ON CONFLICT (tenant, id) DO UPDATE SET data = EXCLUDED.data, product_id = EXCLUDED.product_id",
                            tenant=tenant, id=product.id, parent=product.product_id,
                            data=product.model_dump_json(exclude={"product_id"}))
                else:
                    execute(db, "INSERT INTO products VALUES (:tenant, :id, CAST(:data AS jsonb)) ON CONFLICT (tenant, id) DO UPDATE SET data = EXCLUDED.data",
                            tenant=tenant, id=product.id, data=product.model_dump_json())
            seed_commerce(db, dataset, path.with_name("commerce.json"))
            for index, source in enumerate(dataset.knowledge):
                document = str(index)
                execute(db, "INSERT INTO knowledge_documents VALUES (:tenant, :id, :label, :content)",
                        tenant=tenant, id=document, label=source.label, content=source.content)
                for part, content in enumerate(chunks(source.content)):
                    execute(db, """INSERT INTO knowledge_chunks VALUES
                        (:tenant, :id, :part, :model, :content, CAST(:embedding AS vector))""",
                        tenant=tenant, id=document, part=part, model=EMBEDDING_MODEL,
                        content=content, embedding=json.dumps(embed(source.label + " " + content)))


if __name__ == "__main__":
    seed(Path(__file__).resolve().parents[2] / "seed")
