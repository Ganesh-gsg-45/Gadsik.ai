import logging

from fastapi import FastAPI, Depends, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
import httpx
from slowapi import Limiter, _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded
from .auth.dependencies import get_current_user
from .db.connection import connect_db, disconnect_db, get_pool
from .routers import conversations, documents
from .rag.embeddings import get_embedding_model

from .llm.gemini_client import generate_reply


from .limiter import limiter

logger = logging.getLogger(__name__)

import os
import asyncio
import threading
from contextlib import asynccontextmanager

@asynccontextmanager
async def lifespan(app: FastAPI):
    await connect_db()
    # Pre-warm embedding model in a background thread to prevent blocking server startup.
    threading.Thread(target=get_embedding_model, daemon=True).start()
    yield
    await disconnect_db()

app = FastAPI(title="RAG Based Chatbot API", lifespan=lifespan)
app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)

@app.exception_handler(httpx.ConnectError)
async def db_connect_error_handler(request: Request, exc: httpx.ConnectError):
    return JSONResponse(
        status_code=503,
        content={
            "detail": "Database is unreachable. Your Supabase project may be PAUSED due to inactivity. Please open https://supabase.com/dashboard and click 'Restore project'."
        }
    )

allowed_origins_env = os.environ.get("ALLOWED_ORIGINS", "")
custom_origins = [o.strip() for o in allowed_origins_env.split(",") if o.strip()]

app.add_middleware(
    CORSMiddleware,
    allow_origins=custom_origins,
    allow_origin_regex=r"^https?://(localhost|127\.0\.0\.1)(:\d+)?$" if not custom_origins else None,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type"],
)

@app.middleware("http")
async def add_security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["X-XSS-Protection"] = "1; mode=block"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    return response

app.include_router(conversations.router)
app.include_router(documents.router)

@app.get("/health")
def health_check():
    return {"status": "ok", "service": "rag-based-chatbot"}

@app.get("/health/db")
async def health_check_db():
    try:
        client = get_pool()
        await asyncio.to_thread(lambda: client.table("conversations").select("id").limit(1).execute())
        return {"db_status": "ok"}
    except Exception as e:
        logger.error("Database health check failed: %s", e)
        return JSONResponse(status_code=503, content={"db_status": "error"})

@app.get("/me")
def read_current_user(user_id: str = Depends(get_current_user)):
    return {"user_id": user_id}


@app.get("/test-gemini")
@limiter.limit("5/minute")
def test_gemini(request: Request, user_id: str = Depends(get_current_user)):
    try:
        reply, tokens = generate_reply("Say hello in one short sentence.")
        return {"reply": reply, "tokens_used": tokens}
    except Exception as e:
        logger.error("test-gemini failed: %s", e)
        return JSONResponse(status_code=502, content={"error": "LLM provider request failed"})


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(
        "app.main:app",
        host="127.0.0.1",
        port=8000,
        reload=True,
        reload_excludes=["chroma_db/*", ".chroma_db/*", "*.sqlite3"],
    )
