import time
from functools import lru_cache
from typing import Annotated
from uuid import UUID

import jwt
from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, Field

from app.config import get_settings

bearer = HTTPBearer(auto_error=False)
ALGORITHMS = ("ES256", "RS256")


class User(BaseModel):
    id: UUID
    session_id: UUID = Field(exclude=True)
    email: str | None = None


@lru_cache(maxsize=4)
def signing_keys(issuer: str) -> jwt.PyJWKClient:
    return jwt.PyJWKClient(f"{issuer}/.well-known/jwks.json", lifespan=300, timeout=4)


def get_current_user(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
) -> User:
    if not credentials:
        raise HTTPException(401, "Sign in to access projects.")
    settings = get_settings()
    issuer = settings.auth_issuer.rstrip("/")
    local = settings.app_env in {"local", "test"} and issuer in {
        "http://127.0.0.1:54321",
        "http://127.0.0.1:54321/auth/v1",
        "http://localhost:54321/auth/v1",
    }
    if not local and not issuer.startswith("https://"):
        raise HTTPException(503, "Project sign-in is not configured.")
    token = credentials.credentials
    try:
        header = jwt.get_unverified_header(token)
        kid = header.get("kid")
        if header.get("alg") not in ALGORITHMS or not isinstance(kid, str) or not kid:
            raise jwt.InvalidTokenError()
        key = signing_keys(issuer).get_signing_key(kid)
        claims = jwt.decode(
            token,
            key,
            algorithms=ALGORITHMS,
            audience="authenticated",
            issuer=issuer,
            # Docker Desktop's clock can lead the Windows host after a resume.
            leeway=60 if local else 0,
            options={"require": ["exp", "iat", "sub", "iss", "aud", "role", "session_id"]},
        )
        if claims["role"] != "authenticated" or int(claims["exp"]) <= time.time():
            raise jwt.InvalidTokenError()
        return User(id=claims["sub"], session_id=claims["session_id"], email=claims.get("email"))
    except jwt.PyJWKClientConnectionError as exc:
        raise HTTPException(503, "Sign-in service unavailable.") from exc
    except (jwt.PyJWTError, ValueError, TypeError) as exc:
        raise HTTPException(401, "Invalid or expired session. Sign in again.") from exc


CurrentUser = Annotated[User, Depends(get_current_user)]
