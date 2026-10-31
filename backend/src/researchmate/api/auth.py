"""Supabase JWT verification.

Production/dev: asymmetric signing keys fetched from the project's JWKS endpoint.
Test: HS256 tokens signed with TEST_JWT_SECRET (refused outside ENVIRONMENT=test by Settings).
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from typing import Annotated

import jwt
from fastapi import Depends, Header

from researchmate.api.errors import ApiError
from researchmate.config import Environment, Settings, get_settings


@dataclass(frozen=True)
class CurrentUser:
    id: uuid.UUID
    email: str | None


_jwks_clients: dict[str, jwt.PyJWKClient] = {}


def _jwks_client(url: str) -> jwt.PyJWKClient:
    if url not in _jwks_clients:
        _jwks_clients[url] = jwt.PyJWKClient(url, cache_keys=True)
    return _jwks_clients[url]


def decode_token(token: str, settings: Settings) -> CurrentUser:
    try:
        if settings.environment is Environment.TEST and settings.test_jwt_secret is not None:
            claims = jwt.decode(
                token,
                settings.test_jwt_secret.get_secret_value(),
                algorithms=["HS256"],
                audience=settings.supabase_jwt_audience,
            )
        else:
            if not settings.supabase_jwks_url:
                raise ApiError(500, "auth_not_configured", "Authentication is not configured")
            key = _jwks_client(settings.supabase_jwks_url).get_signing_key_from_jwt(token)
            claims = jwt.decode(
                token,
                key.key,
                algorithms=["ES256", "RS256"],
                audience=settings.supabase_jwt_audience,
                issuer=f"{settings.supabase_url}/auth/v1" if settings.supabase_url else None,
            )
        return CurrentUser(id=uuid.UUID(claims["sub"]), email=claims.get("email"))
    except ApiError:
        raise
    except (jwt.PyJWTError, KeyError, ValueError) as exc:
        raise ApiError(401, "invalid_token", "Invalid or expired token") from exc


async def get_current_user(
    authorization: Annotated[str | None, Header()] = None,
    settings: Settings = Depends(get_settings),  # noqa: B008
) -> CurrentUser:
    if not authorization or not authorization.lower().startswith("bearer "):
        raise ApiError(401, "missing_token", "Missing bearer token")
    return decode_token(authorization.split(" ", 1)[1].strip(), settings)
