import csv
import hashlib
import json
from uuid import UUID, uuid4

from fastapi import APIRouter, HTTPException
from openai import OpenAIError

from .contracts import Slug
from .db import engine, execute
from .embedding import EMBEDDING_MODEL, embed
from .owner_api import draft_state, lock_configuration, require_membership
from .owner_auth import OwnerIdentity
from .owner_ingestion import CatalogueRow, ImportRequest, checksum, extract
from .seed import chunks

router = APIRouter(prefix="/v1/owner/businesses/{tenant}/imports", tags=["owner"])
FIELDS = "id, kind, source, status, preview, error, attempts, version"


def job(db, tenant, job_id):
    row = execute(db, f"SELECT {FIELDS} FROM business_imports WHERE tenant = :tenant AND id = :id",
                  tenant=tenant, id=job_id).mappings().first()
    if row is None:
        raise HTTPException(404, "Import not found.")
    return dict(row)


def approved_origins(db, tenant):
    return draft_state(db, tenant)["draft"]["config"]["allowed_origins"]


def process(tenant, subject, job_id):
    with engine().begin() as db:
        require_membership(db, subject, tenant)
        row = execute(db, """UPDATE business_imports SET attempts = attempts + 1, version = version + 1,
            status = 'queued', error = NULL WHERE tenant = :tenant AND id = :id
            AND status IN ('queued', 'failed') AND attempts < 3 RETURNING raw, version""",
            tenant=tenant, id=job_id).mappings().first()
        if row is None:
            return job(db, tenant, job_id)
        origins = approved_origins(db, tenant)
    try:
        preview = extract(ImportRequest.model_validate_json(row["raw"]), origins)
        status, error = "review", None
    except (ValueError, csv.Error) as exc:
        preview, status, error = None, "failed", str(exc).splitlines()[0][:200]
    with engine().begin() as db:
        require_membership(db, subject, tenant)
        execute(db, """UPDATE business_imports SET preview = CAST(:preview AS jsonb), status = :status, error = :error
            WHERE tenant = :tenant AND id = :id AND version = :version AND status = 'queued'""",
            tenant=tenant, id=job_id, version=row["version"], preview=json.dumps(preview), status=status, error=error)
        return job(db, tenant, job_id)


@router.get("")
def list_imports(tenant: Slug, subject: OwnerIdentity):
    with engine().begin() as db:
        require_membership(db, subject, tenant)
        rows = execute(db, f"""SELECT {FIELDS} FROM business_imports WHERE tenant = :tenant
            ORDER BY created_at DESC LIMIT 30""", tenant=tenant).mappings()
        return [dict(row) for row in rows]


@router.get("/{job_id}")
def get_import(tenant: Slug, job_id: UUID, subject: OwnerIdentity):
    with engine().begin() as db:
        require_membership(db, subject, tenant)
        return job(db, tenant, job_id)


@router.post("")
def stage(tenant: Slug, payload: ImportRequest, subject: OwnerIdentity):
    with engine().begin() as db:
        require_membership(db, subject, tenant)
        digest = checksum(payload)
        identifier = execute(db, """INSERT INTO business_imports
            (tenant, id, kind, source, fingerprint, raw, creator, status)
            VALUES (:tenant, :id, :kind, :source, :digest, :raw, :creator, 'queued')
            ON CONFLICT (tenant, kind, source, fingerprint) DO NOTHING RETURNING id""",
            tenant=tenant, id=uuid4(), kind=payload.kind, source=payload.source,
            digest=digest, raw=payload.model_dump_json(), creator=subject).scalar()
        if identifier is None:
            identifier = execute(db, """SELECT id FROM business_imports
                WHERE tenant = :tenant AND kind = :kind AND source = :source AND fingerprint = :digest""",
                tenant=tenant, kind=payload.kind, source=payload.source, digest=digest).scalar_one()
            return job(db, tenant, identifier)
    return process(tenant, subject, identifier)


@router.post("/{job_id}/retry")
def retry(tenant: Slug, job_id: UUID, subject: OwnerIdentity):
    return process(tenant, subject, job_id)


def doc_id(item):
    return "owner-" + hashlib.sha256(f'{item["kind"]}/{item["source"]}'.encode()).hexdigest()


def retire(db, tenant, item, keep=()):
    if item["kind"] == "csv":
        ids = [entry["product"]["id"] for entry in item["preview"] if entry["product"]["id"] not in keep]
        for table in ("products", "product_variants"):
            execute(db, f"""UPDATE {table} SET data = jsonb_set(data, '{{active}}', 'false')
                WHERE tenant = :tenant AND id = ANY(CAST(:ids AS text[]))""", tenant=tenant, ids=ids)
    else:
        document = doc_id(item)
        execute(db, "DELETE FROM knowledge_chunks WHERE tenant = :tenant AND document_id = :id", tenant=tenant, id=document)
        execute(db, "DELETE FROM knowledge_documents WHERE tenant = :tenant AND id = :id", tenant=tenant, id=document)


def apply_catalogue(db, tenant, rows):
    for row in sorted(rows, key=lambda row: bool(row.parent)):
        product = row.product
        other_table = "products" if row.parent else "product_variants"
        if execute(db, f"SELECT id FROM {other_table} WHERE tenant = :tenant AND id = :id",
                   tenant=tenant, id=product.id).scalar():
            raise HTTPException(409, "Use a new SKU when changing a product into a variant or vice versa.")
        if row.parent:
            execute(db, """INSERT INTO product_variants (tenant, id, product_id, data)
                VALUES (:tenant, :id, :parent, CAST(:data AS jsonb)) ON CONFLICT (tenant, id) DO UPDATE
                SET product_id = EXCLUDED.product_id, data = EXCLUDED.data""",
                tenant=tenant, id=product.id, parent=row.parent, data=product.model_dump_json())
        else:
            execute(db, """INSERT INTO products (tenant, id, data)
                VALUES (:tenant, :id, CAST(:data AS jsonb)) ON CONFLICT (tenant, id) DO UPDATE SET data = EXCLUDED.data""",
                tenant=tenant, id=product.id, data=product.model_dump_json())
        execute(db, """INSERT INTO inventory (tenant, sku, product_id, variant_id, available_quantity)
            VALUES (:tenant, :id, :product, :variant, :stock) ON CONFLICT (tenant, sku) DO NOTHING""",
            tenant=tenant, id=product.id, product=None if row.parent else product.id,
            variant=product.id if row.parent else None, stock=row.stock)


@router.post("/{job_id}/approve")
def approve(tenant: Slug, job_id: UUID, subject: OwnerIdentity):
    with engine().begin() as db:
        require_membership(db, subject, tenant)
        candidate = job(db, tenant, job_id)
    if candidate["status"] == "approved":
        return candidate
    if candidate["status"] != "review":
        raise HTTPException(409, "Import is not ready for approval.")
    preview = candidate["preview"]
    if candidate["kind"] != "csv":
        try:
            vectors = [(chunk, embed(preview["label"] + " " + chunk)) for chunk in chunks(preview["text"])]
        except (OpenAIError, ValueError, RuntimeError, OSError):
            raise HTTPException(503, "Indexing could not finish. Retry approval.") from None
    with engine().begin() as db:
        require_membership(db, subject, tenant)
        lock_configuration(db, tenant)
        execute(db, "SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))", key=f"commerce-catalogue/{tenant}")
        current = job(db, tenant, job_id)
        if current["status"] == "approved":
            return current
        if current["status"] != "review" or current["version"] != candidate["version"]:
            raise HTTPException(409, "Import changed. Review it again.")
        previous = execute(db, f"""SELECT {FIELDS} FROM business_imports
            WHERE tenant = :tenant AND kind = :kind AND status = 'approved'
            AND (kind = 'csv' OR source = :source)""",
            tenant=tenant, kind=current["kind"], source=current["source"]).mappings().all()
        if current["kind"] == "csv":
            rows = [CatalogueRow.model_validate(row) for row in preview]
            keep = {row.product.id for row in rows}
            from .contracts import origin_of
            if any(origin_of(row.product.url) not in approved_origins(db, tenant) for row in rows):
                raise HTTPException(409, "Product URLs must still match approved origins.")
        else:
            keep = ()
        for other in previous:
            retire(db, tenant, other, keep)
            execute(db, "UPDATE business_imports SET status = 'superseded' WHERE tenant = :tenant AND id = :id",
                    tenant=tenant, id=other["id"])
        if current["kind"] == "csv":
            apply_catalogue(db, tenant, rows)
        else:
            document = doc_id(current)
            execute(db, """INSERT INTO knowledge_documents (tenant, id, label, content)
                VALUES (:tenant, :id, :label, :content)""",
                tenant=tenant, id=document, label=preview["label"], content=preview["text"])
            for part, (text, vector) in enumerate(vectors):
                execute(db, """INSERT INTO knowledge_chunks (tenant, document_id, part, model, content, embedding)
                    VALUES (:tenant, :id, :part, :model, :content, CAST(:embedding AS vector))""",
                    tenant=tenant, id=document, part=part, model=EMBEDDING_MODEL,
                    content=text, embedding=json.dumps(vector))
        execute(db, "UPDATE business_imports SET status = 'approved' WHERE tenant = :tenant AND id = :id",
                tenant=tenant, id=job_id)
        return job(db, tenant, job_id)


@router.delete("/{job_id}")
def remove(tenant: Slug, job_id: UUID, subject: OwnerIdentity):
    with engine().begin() as db:
        require_membership(db, subject, tenant)
        lock_configuration(db, tenant)
        execute(db, "SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))", key=f"commerce-catalogue/{tenant}")
        item = job(db, tenant, job_id)
        if item["status"] == "approved":
            retire(db, tenant, item)
        execute(db, """UPDATE business_imports SET status = 'removed', raw = '', preview = NULL
            WHERE tenant = :tenant AND id = :id""", tenant=tenant, id=job_id)
        return job(db, tenant, job_id)


@router.post("/{job_id}/refresh")
def refresh(tenant: Slug, job_id: UUID, subject: OwnerIdentity):
    with engine().begin() as db:
        require_membership(db, subject, tenant)
        current = job(db, tenant, job_id)
        if current["kind"] != "url" or current["status"] != "approved":
            raise HTTPException(409, "Refresh requires an approved URL import.")
        revision = job_id
    return stage(tenant, ImportRequest(kind="url", source=current["source"], revision=revision), subject)
