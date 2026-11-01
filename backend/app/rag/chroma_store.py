import chromadb
from ..config import settings

_client = None


def get_chroma_client() -> chromadb.PersistentClient:
    global _client
    if _client is None:
        _client = chromadb.PersistentClient(path=settings.CHROMA_PATH)
    return _client


def get_or_create_collection(collection_name: str):
   
    client = get_chroma_client()
    return client.get_or_create_collection(
        name=collection_name,
        metadata={"hnsw:space": "cosine"},
    )


def store_chunks(
    collection_name: str,
    chunks: list[dict],
    embeddings: list[list[float]],
) -> int:
  
    collection = get_or_create_collection(collection_name)

    ids = [str(chunk["chunk_id"]) for chunk in chunks]
    texts = [chunk["text"] for chunk in chunks]
    metadatas = [
        {
            "page_number": chunk["page_number"],
            "chunk_index": chunk.get("chunk_index", i),
            "document_id": collection_name,
        }
        for i, chunk in enumerate(chunks)
    ]

    collection.upsert(
        ids=ids,
        embeddings=embeddings,
        documents=texts,
        metadatas=metadatas,
    )

    return collection.count()


def delete_collection(collection_name: str) -> bool:
  
    client = get_chroma_client()
    try:
        client.delete_collection(name=collection_name)
        return True
    except Exception:
        return False


def query_collection(
    collection_name: str,
    query_embedding: list[float],
    top_k: int = 6,
    n_candidates: int = 15,
    max_distance: float = 0.7,
) -> list[dict]:

    collection = get_or_create_collection(collection_name)

    count = collection.count()
    if count == 0:
        return []

    # Never request more results than exist in the collection
    actual_candidates = min(n_candidates, count)

    results = collection.query(
        query_embeddings=[query_embedding],
        n_results=actual_candidates,
        include=["documents", "metadatas", "distances"],
    )

    retrieved: list[dict] = []
    for i in range(len(results["ids"][0])):
        distance = results["distances"][0][i]
        if distance > max_distance:
            # Results are sorted by distance ascending, so once we exceed the
            # threshold all subsequent results will also exceed it.
            break

        retrieved.append({
            "chunk_id": results["ids"][0][i],
            "text": results["documents"][0][i],
            "page_number": results["metadatas"][0][i]["page_number"],
            "chunk_index": results["metadatas"][0][i].get("chunk_index", i),
            "distance": round(distance, 4),
            # cosine_sim = 1 - distance (valid when embeddings are unit-normalized)
            "score": round(max(0.0, 1.0 - distance), 4),
        })

        if len(retrieved) >= top_k:
            break

    return retrieved


def get_all_chunks(collection_name: str) -> list[dict]:
    """
    Retrieves all chunks from a collection (used for full-text analysis / summarization).
    """
    collection = get_or_create_collection(collection_name)
    data = collection.get()
    chunks = []
    if data and data.get("documents"):
        for i, doc_text in enumerate(data["documents"]):
            page_num = data["metadatas"][i].get("page_number", 1) if data.get("metadatas") else 1
            chunks.append({
                "chunk_id": data["ids"][i],
                "text": doc_text,
                "page_number": page_num,
            })
    return chunks