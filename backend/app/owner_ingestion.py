import base64
import csv
import hashlib
import io
import json
import os
import subprocess
import sys
from typing import Annotated, Literal
from uuid import UUID

from pydantic import Field

from .contracts import Contract, Product, Slug, origin_of
from .ingest_worker import MAX_BYTES, MAX_TEXT


class ImportRequest(Contract):
    revision: Annotated[UUID, Field(strict=False)] | None = None
    kind: Literal["csv", "txt", "pdf", "url"]
    source: Annotated[str, Field(min_length=1, max_length=500)]
    content: Annotated[str, Field(max_length=699052)] = ""


class CatalogueRow(Contract):
    product: Product
    parent: Slug | None = None
    stock: Annotated[int, Field(ge=0, le=10000)] = 0


def catalogue_rows(content, origins):
    required = {"id", "name", "category", "price_minor", "currency", "url"}
    optional = {"stock", "parent", "attributes"}
    reader = csv.DictReader(io.StringIO(content.lstrip(chr(65279))), strict=True)
    columns = reader.fieldnames or []
    if not required <= set(columns) or set(columns) - required - optional or len(set(columns)) != len(columns):
        raise ValueError("CSV headers are invalid.")
    rows, seen = [], set()
    for raw in reader:
        if len(rows) >= 100 or None in raw or any(value is None for value in raw.values()):
            raise ValueError("Use at most 100 complete rows.")
        fields = {key: raw[key].strip() for key in required}
        if not fields["price_minor"].isascii() or not fields["price_minor"].isdigit() or len(fields["price_minor"]) > 8:
            raise ValueError("Prices must be integer cents.")
        value = Product.model_validate({**fields, "price_minor": int(fields["price_minor"]),
                                       "attributes": json.loads(raw.get("attributes") or "{}")})
        if not value.name or not value.category or origin_of(value.url) not in origins or value.id in seen:
            raise ValueError("Check product names, categories, unique IDs and approved product URLs.")
        stock = raw.get("stock") or "0"
        if not stock.isascii() or not stock.isdigit() or len(stock) > 5:
            raise ValueError("Stock must be a whole number.")
        rows.append(CatalogueRow(product=value, stock=int(stock), parent=raw.get("parent") or None))
        seen.add(value.id)
    parents = {row.product.id for row in rows if row.parent is None}
    if not rows or any(row.parent and row.parent not in parents for row in rows):
        raise ValueError("Each variant requires a parent product in the CSV.")
    return [row.model_dump(mode="json") for row in rows]


def worker(kind, data):
    allowed_env = {"PATH", "SYSTEMROOT", "WINDIR", "TEMP", "TMP", "PYTHONPATH"}
    env = {key: value for key, value in os.environ.items() if key.upper() in allowed_env}
    try:
        result = subprocess.run([sys.executable, "-B", "-m", "app.ingest_worker", kind],
                                input=data, capture_output=True, timeout=12, env=env, check=False)
    except (subprocess.TimeoutExpired, OSError):
        raise ValueError("Source extraction failed or exceeded its time limit.") from None
    if result.returncode:
        raise ValueError("Source extraction failed. Check file format or public URL and approved origins.")
    return json.loads(result.stdout)


def extract(request, origins):
    encoded = request.content.encode()
    if request.kind == "csv":
        if len(encoded) > MAX_BYTES:
            raise ValueError("CSV is too large.")
        return catalogue_rows(request.content, origins)
    if request.kind == "pdf":
        data = base64.b64decode(encoded, validate=True)
        if len(data) > MAX_BYTES or not data.startswith(b"%PDF-"):
            raise ValueError("Choose a valid PDF under 512 KiB.")
        content = worker("pdf", data)
    elif request.kind == "url":
        if encoded or origin_of(request.source) not in origins:
            raise ValueError("Register the exact source origin first.")
        content = worker("url", json.dumps({"url": request.source, "approved": origins}).encode())
    else:
        if len(encoded) > MAX_BYTES or any(ord(ch) < 32 and ord(ch) not in {9, 10, 13} for ch in request.content):
            raise ValueError("Use a plain UTF-8 text document.")
        content = request.content.strip()
    if not content or len(content) > MAX_TEXT:
        raise ValueError("Use non-empty text under 18,000 characters.")
    return {"label": request.source, "text": content}


def checksum(request):
    return hashlib.sha256(request.model_dump_json().encode()).hexdigest()
