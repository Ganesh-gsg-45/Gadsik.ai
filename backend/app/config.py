import os
from pathlib import Path
from dotenv import load_dotenv

env_path = Path(__file__).resolve().parent.parent / ".env"
load_dotenv(dotenv_path=env_path)

_BACKEND_DIR = Path(__file__).resolve().parent.parent

class Settings:
    SUPABASE_URL: str = os.environ["SUPABASE_URL"]
    DATABASE_URL: str = os.environ.get("DATABASE_URL", "")
    GEMINI_API_KEY: str = os.environ["GEMINI_API_KEY"]
    SUPABASE_SERVICE_ROLE_KEY: str = os.environ["SUPABASE_SERVICE_ROLE_KEY"]
    SUPABASE_ANON_KEY: str = os.environ.get("SUPABASE_ANON_KEY", "")
    GROQ_API_KEY: str = os.environ.get("GROQ_API_KEY", "")

    CHROMA_PATH: str = str(_BACKEND_DIR / ".chroma_db")
    VECTOR_STORE_BACKEND: str = os.environ.get("VECTOR_STORE_BACKEND", "chroma").strip().lower()
    VECTOR_STORE_DUAL_WRITE: bool = os.environ.get("VECTOR_STORE_DUAL_WRITE", "").strip().lower() in ("1", "true", "yes")

    # Centralized model configuration (each role configurable via .env)
    TEXT_MODEL: str = os.environ.get("TEXT_MODEL", "openai/gpt-oss-20b")
    REWRITE_MODEL: str = os.environ.get("REWRITE_MODEL", "llama-3.1-8b-instant")
    VISION_MODEL: str = os.environ.get("VISION_MODEL", "gemini-2.5-flash")
    GROQ_VISION_MODEL: str = os.environ.get("GROQ_VISION_MODEL", "qwen/qwen3.8-27b")
    EMBEDDING_MODEL: str = os.environ.get("EMBEDDING_MODEL", "all-MiniLM-L6-v2")

settings = Settings()
