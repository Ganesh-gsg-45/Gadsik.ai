import logging
from ..config import settings

logger = logging.getLogger(__name__)

_model = None
_BGE_QUERY_PREFIX = "Represent this sentence for searching relevant passages: "


def get_embedding_model():
    """
    Lazily imports `sentence_transformers` and loads the configured
    EMBEDDING_MODEL once. Tries local cache first (`local_files_only=True`)
    to avoid HuggingFace Hub network latency on restart.
    """
    global _model
    if _model is None:
        from sentence_transformers import SentenceTransformer

        model_name = settings.EMBEDDING_MODEL
        try:
            _model = SentenceTransformer(model_name, local_files_only=True)
            logger.info("[Embeddings] Loaded '%s' from local cache.", model_name)
        except Exception:
            logger.info("[Embeddings] Downloading '%s' from HuggingFace Hub...", model_name)
            _model = SentenceTransformer(model_name)
    return _model


def embed_texts(texts: list[str]) -> list[list[float]]:
    """
    Embeds a batch of texts for indexing document chunks.

    normalize_embeddings=True produces unit-norm vectors so that the cosine
    distance stored in ChromaDB / pgvector is accurate and comparable across documents.
    batch_size=128 balances CPU throughput without blowing memory.
    """
    model = get_embedding_model()
    embeddings = model.encode(
        texts,
        batch_size=128,
        show_progress_bar=False,
        normalize_embeddings=True,   # <-- unit-normalize for cosine similarity
        convert_to_numpy=True,
    )
    return embeddings.tolist()


def embed_query(text: str) -> list[float]:
    """
    Embeds a single query string at retrieval time.
    Adds BGE's recommended retrieval prefix automatically when using a BGE model.
    """
    model = get_embedding_model()
    query_text = (
        f"{_BGE_QUERY_PREFIX}{text}"
        if "bge" in settings.EMBEDDING_MODEL.lower()
        else text
    )
    embedding = model.encode(
        query_text,
        normalize_embeddings=True,   # <-- must match indexing normalization
        convert_to_numpy=True,
    )
    return embedding.tolist()