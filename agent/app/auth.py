"""OIDC / JWT authentication against Amazon Cognito.

Two layers of defense-in-depth protect the agent so only a few org members reach it:

  1. The ALB Ingress performs Cognito OIDC authentication (see k8s/ingress.yaml),
     so unauthenticated traffic never reaches the pod.
  2. This middleware independently validates the JWT (signature via JWKS, issuer,
     audience, expiry) and optionally enforces a Cognito group allow-list.

Validating in the app as well means the pod is still protected if someone reaches
it directly inside the cluster.
"""
from __future__ import annotations

import logging
import time

import httpx
from fastapi import HTTPException, Request
from jose import jwt
from jose.exceptions import JWTError

from .config import get_settings

logger = logging.getLogger(__name__)

_jwks_cache: dict = {"keys": [], "fetched_at": 0.0}
_JWKS_TTL = 3600.0


async def _get_jwks() -> list[dict]:
    s = get_settings()
    now = time.time()
    if _jwks_cache["keys"] and now - _jwks_cache["fetched_at"] < _JWKS_TTL:
        return _jwks_cache["keys"]
    async with httpx.AsyncClient(timeout=5.0) as client:
        resp = await client.get(s.oidc_jwks_url)
        resp.raise_for_status()
        keys = resp.json()["keys"]
    _jwks_cache.update(keys=keys, fetched_at=now)
    return keys


def _signing_key(token: str, keys: list[dict]) -> dict:
    header = jwt.get_unverified_header(token)
    for key in keys:
        if key["kid"] == header["kid"]:
            return key
    raise HTTPException(status_code=401, detail="No matching JWKS key for token")


async def verify_request(request: Request) -> dict:
    """Validate the bearer token and return its claims. Raises 401/403 otherwise."""
    s = get_settings()
    if not s.oidc_enabled:
        return {"sub": "anonymous", "groups": []}

    auth_header = request.headers.get("authorization", "")
    if not auth_header.lower().startswith("bearer "):
        raise HTTPException(status_code=401, detail="Missing bearer token")
    token = auth_header.split(" ", 1)[1].strip()

    keys = await _get_jwks()
    key = _signing_key(token, keys)
    try:
        claims = jwt.decode(
            token,
            key,
            algorithms=["RS256"],
            audience=s.oidc_audience or None,
            issuer=s.oidc_issuer or None,
            options={"verify_aud": bool(s.oidc_audience)},
        )
    except JWTError as exc:
        raise HTTPException(status_code=401, detail=f"Invalid token: {exc}") from exc

    allowed = s.allowed_groups
    if allowed:
        groups = claims.get("cognito:groups", []) or []
        if not any(g in allowed for g in groups):
            raise HTTPException(status_code=403, detail="User not in an allowed group")

    return claims
