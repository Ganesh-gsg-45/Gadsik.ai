import logging
from supabase import create_client
from ..config import settings

logger = logging.getLogger(__name__)
supabase_admin = create_client(settings.SUPABASE_URL, settings.SUPABASE_SERVICE_ROLE_KEY)

BUCKET_NAME = "documents"


def upload_file(user_id: str, document_id: str, filename: str, file_bytes: bytes) -> str:
    """
    Uploads file bytes to Supabase Storage under a user-isolated path.
    Returns the storage path (not a public URL, since bucket is private).
    """
    path = f"{user_id}/{document_id}/{filename}"
    supabase_admin.storage.from_(BUCKET_NAME).upload(
        path,
        file_bytes,
        file_options={"content-type": "application/pdf"}
    )
    return path


def delete_file(storage_path: str) -> bool:
    """Deletes a stored PDF from Supabase Storage. Returns True if removed."""
    if not storage_path or storage_path == "pending":
        return False
    try:
        supabase_admin.storage.from_(BUCKET_NAME).remove([storage_path])
        return True
    except Exception as e:
        logger.warning("[Storage] Failed to delete %s: %s", storage_path, e)
        return False


def download_file(storage_path: str) -> bytes | None:
    """Downloads raw PDF bytes from Supabase Storage on demand (for Stage 4 visual RAG)."""
    if not storage_path or storage_path == "pending":
        return None
    try:
        data = supabase_admin.storage.from_(BUCKET_NAME).download(storage_path)
        return bytes(data) if data else None
    except Exception as e:
        logger.warning("[Storage] Failed to download %s: %s", storage_path, e)
        return None