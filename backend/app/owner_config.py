from typing import Annotated, Literal
from urllib.parse import urlsplit
from uuid import UUID
from zoneinfo import ZoneInfo

from pydantic import Field, field_validator

from .contracts import Business, Contract, origin_of


def registered_origin(value):
    origin = origin_of(value)
    parts = urlsplit(value)
    if (origin != value or parts.port == 0 or any(ord(ch) <= 32 or ch in (chr(92), "*", ";") for ch in value)
            or (parts.scheme != "https" and parts.hostname not in {"localhost", "127.0.0.1", "::1"})):
        raise ValueError("Use an exact HTTPS origin or a loopback HTTP origin")
    return value


class Draft(Contract):
    config: Business
    website: str = ""
    timezone: str = "UTC"
    low_stock_threshold: Annotated[int, Field(ge=1, le=9999)] = 3
    tone: Literal["friendly", "formal", "concise"] = "friendly"
    position: Literal["left", "right"] = "right"

    @field_validator("timezone")
    @classmethod
    def validate_zone(cls, value):
        try:
            ZoneInfo(value)
        except (ValueError, KeyError):
            raise ValueError("Expected a timezone name") from None
        return value

    @field_validator("website")
    @classmethod
    def validate_website(cls, value):
        if value:
            registered_origin(origin_of(value))
        return value

    @field_validator("config")
    @classmethod
    def validate_origins(cls, value):
        if len(value.allowed_origins) > 20:
            raise ValueError("At most twenty registered origins")
        for origin in value.allowed_origins:
            registered_origin(origin)
        return value


class DraftEdit(Draft):
    expected_version: Annotated[int, Field(ge=0)]


class PublishInput(Contract):
    expected_version: Annotated[int, Field(ge=0)]


class RevertInput(Contract):
    publication_id: Annotated[UUID, Field(strict=False)]
