import json
import re

from .contracts import Business, Product, Source
from .db import execute
from .embedding import AI_MODE, EMBEDDING_MODEL, embed


def business(db, tenant):
    data = execute(db, "SELECT configuration FROM businesses WHERE public_id = :tenant AND published", tenant=tenant).scalar()
    return Business.model_validate(data) if data else None


def catalogue(db, tenant):
    rows = execute(db, """SELECT data FROM products WHERE tenant = :tenant
        UNION ALL SELECT v.data FROM product_variants v JOIN products p
          ON v.tenant = p.tenant AND v.product_id = p.id
          WHERE v.tenant = :tenant AND (p.data->>'active')::boolean""", tenant=tenant).scalars()
    return sorted((p for row in rows if (p := Product.model_validate(row)).active),
                  key=lambda p: (p.price_minor, p.id))


def tokens(value):
    return {word.removesuffix("s") for word in re.findall(r"[\w-]+", value.casefold())}


def matches(p, f):
    keywords = " ".join([p.name, p.category, *map(str, p.attributes.values())])
    return (
        tokens(f.query) <= tokens(keywords)
        and (f.category is None or tokens(f.category) == tokens(p.category))
        and (f.max_price_minor is None or p.price_minor <= f.max_price_minor)
        and all(type(p.attributes.get(k)) is type(v) and p.attributes[k] == v for k, v in f.attributes.items())
        and all(type(p.attributes.get(k)) is int and p.attributes[k] >= v for k, v in f.minimum_attributes.items())
    )


def knowledge(db, tenant, question, limit):
    rows = execute(db, """SELECT d.label, c.content FROM knowledge_chunks c JOIN knowledge_documents d
        ON c.tenant = d.tenant AND c.document_id = d.id
        WHERE c.tenant = :tenant AND c.model = :model
          AND (c.embedding <=> CAST(:vector AS vector)) < :distance
        ORDER BY c.embedding <=> CAST(:vector AS vector), c.document_id, c.part LIMIT :limit""",
        tenant=tenant, model=EMBEDDING_MODEL, vector=json.dumps(embed(question)),
        distance=0.78 if AI_MODE == "mock" else 0.66, limit=limit).mappings()
    return [Source.model_validate(dict(row)) for row in rows]
