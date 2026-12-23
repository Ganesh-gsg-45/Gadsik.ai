import os
from fastapi import Request
from slowapi import Limiter
from .auth.dependencies import verify_bearer_token

_TRUST_PROXY_HEADERS = os.environ.get("TRUST_PROXY_HEADERS", "").lower() in ("1", "true", "yes")


def _get_user_id_for_limiter(request: Request) -> str:
    """
    Key function for slowapi: rate-limit by verified JWT subject (user_id)
    using the shared negative-cached verifier so invalid tokens cannot trigger
    repeated JWKS fetches or spoof another user's bucket.
    Falls back to client IP; X-Forwarded-For is only trusted when
    TRUST_PROXY_HEADERS=true is explicitly enabled.
    """
    auth = request.headers.get("authorization", "")
    if auth.startswith("Bearer "):
        token = auth.removeprefix("Bearer ").strip()
        try:
            payload = verify_bearer_token(token)
            user_id = payload.get("sub")
            if user_id:
                return f"user:{user_id}"
        except Exception:
            pass

    if _TRUST_PROXY_HEADERS:
        forwarded = request.headers.get("x-forwarded-for")
        if forwarded:
            return f"ip:{forwarded.split(',')[0].strip()}"

    return f"ip:{request.client.host if request.client else 'unknown'}"


limiter = Limiter(key_func=_get_user_id_for_limiter)
