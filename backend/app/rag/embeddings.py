from sentence_transformers import SentenceTransformer

_model = None


def get_embedding_model() -> SentenceTransformer:
    """
    Lazily loads the embedding model once and reuses it across calls.
    The model is loaded in a background thread at startup (see main.py lifespan)
    so the first real request does not pay the cold-start penalty.
    """
    global _model
    if _model is None:
        _model = SentenceTransformer("all-MiniLM-L6-v2")
    return _model


def embed_texts(texts: list[str]) -> list[list[float]]:
    """
    Embeds a batch of texts for indexing document chunks.

    normalize_embeddings=True produces unit-norm vectors so that the cosine
    distance stored in ChromaDB is accurate and comparable across documents.
    batch_size=64 balances CPU throughput without blowing memory.
    """
    model = get_embedding_model()
    embeddings = model.encode(
        texts,
        batch_size=64,
        show_progress_bar=False,
        normalize_embeddings=True,   # <-- unit-normalize for cosine similarity
        convert_to_numpy=True,
    )
    return embeddings.tolist()


def embed_query(text: str) -> list[float]:
    """
    Embeds a single query string at retrieval time.
    Must use the same normalization as embed_texts so distances are comparable.
    """
    model = get_embedding_model()
    embedding = model.encode(
        text,
        normalize_embeddings=True,   # <-- must match indexing normalization
        convert_to_numpy=True,
    )
    return embedding.tolist()