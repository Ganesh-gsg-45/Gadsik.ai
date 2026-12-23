import hashlib
import time
import jwt
from jwt import PyJWKClient
from fastapi import Header, HTTPException
from ..config import settings

JWKS_URL = f"{settings.SUPABASE_URL}/auth/v1/.well-known/jwks.json"
jwks_client = PyJWKClient(JWKS_URL, cache_keys=True, max_cached_keys=16, lifespan=3600)

# Short-lived cache of rejected token hashes to prevent repeated JWKS fetches
# when bombarded with malformed Bearer tokens containing random `kid` headers.
_INVALID_TOKEN_TTL_SECONDS = 60
_INVALID_TOKEN_CACHE_MAX = 1024
_invalid_token_cache: dict[str, float] = {}


def _is_cached_invalid(token_hash: str) -> bool:
    exp = _invalid_token_cache.get(token_hash)
    if exp is None:
        return False
    if exp < time.monotonic():
        _invalid_token_cache.pop(token_hash, None)
        return False
    return True


def _cache_invalid(token_hash: str) -> None:
    if len(_invalid_token_cache) >= _INVALID_TOKEN_CACHE_MAX:
        # Evict oldest expired/arbitrary entries
        now = time.monotonic()
        expired = [k for k, v in _invalid_token_cache.items() if v < now]
        for k in expired:
            _invalid_token_cache.pop(k, None)
        if len(_invalid_token_cache) >= _INVALID_TOKEN_CACHE_MAX:
            _invalid_token_cache.clear()
    _invalid_token_cache[token_hash] = time.monotonic() + _INVALID_TOKEN_TTL_SECONDS


def verify_bearer_token(token: str) -> dict:
    """Verify a Supabase ES256 JWT using cached JWKS keys and return its payload."""
    token_hash = hashlib.sha256(token.encode("utf-8")).hexdigest()[:32]
    if _is_cached_invalid(token_hash):
        raise jwt.InvalidTokenError("Token previously rejected")

    try:
        signing_key = jwks_client.get_signing_key_from_jwt(token)
        return jwt.decode(
            token,
            signing_key.key,
            algorithms=["ES256"],
            audience="authenticated",
            issuer=f"{settings.SUPABASE_URL}/auth/v1",
        )
    except jwt.ExpiredSignatureError:
        _cache_invalid(token_hash)
        raise
    except jwt.PyJWTError:
        _cache_invalid(token_hash)
        raise


def get_current_user(authorization: str = Header(...)) -> str:
    if not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Missing or malformed Authorization header")

    token = authorization.removeprefix("Bearer ").strip()

    try:
        payload = verify_bearer_token(token)
    except jwt.ExpiredSignatureError:
        raise HTTPException(status_code=401, detail="Token expired")
    except jwt.PyJWTError:
        raise HTTPException(status_code=401, detail="Invalid token")

    user_id = payload.get("sub")
    if not user_id:
        raise HTTPException(status_code=401, detail="Token missing subject claim")

    return user_id