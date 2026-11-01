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

settings = Settings()
