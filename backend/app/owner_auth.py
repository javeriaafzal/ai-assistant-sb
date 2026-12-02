import base64
import json
import os
import time
from typing import Annotated
from uuid import UUID

import httpx
from fastapi import Depends, HTTPException, Request


def owner_subject(request: Request) -> UUID:
    scheme, _, token = request.headers.get("Authorization", "").partition(" ")
    if scheme.lower() != "bearer" or len(token) > 8192 or token.count(".") != 2:
        raise HTTPException(401, "Owner authentication required.")
    endpoint = os.getenv("OWNER_AUTH_URL", "").rstrip("/")
    issuer = os.getenv("OWNER_AUTH_ISSUER", "").rstrip("/")
    key = os.getenv("OWNER_AUTH_PUBLIC_KEY", "")
    if not endpoint or not issuer or not key:
        raise HTTPException(503, "Owner authentication is unavailable.")
    try:
        segment = token.split(".")[1]
        claims = json.loads(base64.urlsafe_b64decode(segment + "=" * (-len(segment) % 4)))
        if not isinstance(claims, dict):
            raise TypeError
        subject = UUID(claims["sub"])
        if claims.get("iss") != issuer or claims.get("aud") != "authenticated":
            raise ValueError
        expiration = claims["exp"]
        if type(expiration) is not int or expiration <= time.time():
            raise ValueError
    except (KeyError, TypeError, ValueError):
        raise HTTPException(401, "Invalid owner session.") from None
    try:
        response = httpx.get(endpoint + "/user", headers={"Authorization": "Bearer " + token, "apikey": key},
                             timeout=3, follow_redirects=False)
    except httpx.RequestError:
        raise HTTPException(503, "Owner authentication is unavailable.") from None
    if response.status_code in {400, 401, 403, 404}:
        raise HTTPException(401, "Invalid owner session.")
    if response.status_code != 200:
        raise HTTPException(503, "Owner authentication is unavailable.")
    try:
        user = response.json()
        if UUID(user["id"]) != subject or not user.get("email_confirmed_at"):
            raise ValueError
    except (KeyError, TypeError, ValueError):
        raise HTTPException(401, "Verified owner identity required.") from None
    return subject


OwnerIdentity = Annotated[UUID, Depends(owner_subject)]
