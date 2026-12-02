import os
from typing import Annotated, Literal

import httpx
from fastapi import APIRouter, Header, HTTPException
from pydantic import BaseModel, ConfigDict, Field

router = APIRouter(prefix="/v1/owner/auth", tags=["owner"])


class Credentials(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True)
    email: Annotated[str, Field(min_length=3, max_length=254, pattern=r"^[^\s@]+@[^\s@]+\.[^\s@]+$")]
    password: Annotated[str, Field(min_length=8, max_length=128)]


def send(path, *, body=None, authorization=None):
    endpoint = os.getenv("OWNER_AUTH_URL", "").rstrip("/")
    key = os.getenv("OWNER_AUTH_PUBLIC_KEY", "")
    if not endpoint or not key:
        raise HTTPException(503, "Owner authentication is unavailable.")
    headers = {"apikey": key}
    if authorization:
        headers["Authorization"] = authorization
    try:
        response = httpx.post(endpoint + path, json=body, headers=headers, timeout=5, follow_redirects=False)
    except httpx.RequestError:
        raise HTTPException(503, "Owner authentication is unavailable.") from None
    if response.status_code >= 500:
        raise HTTPException(503, "Owner authentication is unavailable.")
    if response.status_code == 429:
        raise HTTPException(429, "Try again later.")
    if not response.is_success:
        raise HTTPException(401, "Owner sign-in failed or email verification is pending.")
    return response


@router.post("/{action}")
def sign_in(action: Literal["signup", "login"], payload: Credentials):
    path = "/signup" if action == "signup" else "/token?grant_type=password"
    result = send(path, body=payload.model_dump()).json()
    # Keep only the short-lived access credential in the browser.
    return {"access_token": result.get("access_token"), "verification_pending": not result.get("access_token")}


@router.post("/logout/session")
def sign_out(authorization: str = Header(max_length=8192)):
    if not authorization.startswith("Bearer "):
        raise HTTPException(401, "Owner authentication required.")
    send("/logout?scope=local", authorization=authorization)
    return {"signed_out": True}
