import asyncio
import time
import logging
from uuid import UUID
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from ..auth.dependencies import get_current_user
from ..db.connection import get_pool
from ..db import conversations as conv_repo
from ..db import messages as msg_repo
from ..db import documents as doc_repo
from ..db.usage import log_usage_event
from ..schemas.conversation import ConversationCreate, ConversationOut
from ..schemas.message import MessageCreate, MessageOut
from ..llm.gemini_client import generate_reply
from ..rag.embeddings import embed_query
from ..rag.chroma_store import (
    collection_exists,
    query_collection_hybrid,
    delete_collection as delete_chroma_collection,
)
from ..rag.langchain_rag import generate_rag_answer_langchain, rewrite_query_with_history
from ..rag.visual_rag import (
    generate_visual_rag_answer,
    is_visual_query,
    render_pdf_pages_as_jpegs,
    select_visual_pages,
)
from ..storage.supabase_storage import (
    delete_file as delete_storage_file,
    download_file as download_storage_file,
)
from ..limiter import limiter
from pydantic import BaseModel
from typing import Optional

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/conversations", tags=["conversations"])

# Retain strong references to fire-and-forget tasks so they are not GC'd mid-flight.
_background_tasks: set[asyncio.Task] = set()

# Maximum number of chat-history messages to include in plain (no-document) chat.
# Prevents unbounded context growth and reduces token cost.
_MAX_HISTORY_MESSAGES = 20

# Maximum number of documents queried in a single multi-doc RAG request.
_MAX_MULTI_DOC_IDS = 5


@router.post("", response_model=ConversationOut)
@limiter.limit("20/minute")
async def create_conversation(
    request: Request,
    body: ConversationCreate,
    user_id: str = Depends(get_current_user),
):
    pool = get_pool()
    result = await conv_repo.create_conversation(pool, user_id, body.title)
    return result


@router.get("", response_model=list[ConversationOut])
async def list_conversations(
    user_id: str = Depends(get_current_user),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
):
    pool = get_pool()
    return await conv_repo.list_conversations(pool, user_id, limit=limit, offset=offset)


@router.get("/{conversation_id}", response_model=ConversationOut)
async def get_conversation(
    conversation_id: UUID,
    user_id: str = Depends(get_current_user),
):
    pool = get_pool()
    result = await conv_repo.get_conversation(pool, str(conversation_id), user_id)
    if result is None:
        raise HTTPException(status_code=404, detail="Conversation not found")
    return result


# ── List messages in a conversation ──────────────────────────────────────────

@router.get("/{conversation_id}/messages", response_model=list[MessageOut])
async def list_messages(
    conversation_id: UUID,
    user_id: str = Depends(get_current_user),
    limit: int = Query(100, ge=1, le=500),
    offset: int = Query(0, ge=0),
):
    """Return paginated message history for a conversation (oldest first)."""
    pool = get_pool()
    convo = await conv_repo.get_conversation(pool, str(conversation_id), user_id)
    if convo is None:
        raise HTTPException(status_code=404, detail="Conversation not found")
    return await msg_repo.get_messages(pool, str(conversation_id), limit=limit, offset=offset)


# ── Rename a conversation ─────────────────────────────────────────────────────

class ConversationUpdate(BaseModel):
    title: Optional[str] = None


@router.patch("/{conversation_id}", response_model=ConversationOut)
@limiter.limit("30/minute")
async def update_conversation(
    request: Request,
    conversation_id: UUID,
    body: ConversationUpdate,
    user_id: str = Depends(get_current_user),
):
    """Update a conversation's title."""
    pool = get_pool()
    convo = await conv_repo.get_conversation(pool, str(conversation_id), user_id)
    if convo is None:
        raise HTTPException(status_code=404, detail="Conversation not found")
    result = await conv_repo.update_conversation(pool, str(conversation_id), user_id, title=body.title)
    return result


# ── Delete a conversation ─────────────────────────────────────────────────────

@router.delete("/{conversation_id}", status_code=204)
@limiter.limit("20/minute")
async def delete_conversation(
    request: Request,
    conversation_id: UUID,
    user_id: str = Depends(get_current_user),
):
    """Delete a conversation, all its messages, ChromaDB vector collections, and stored PDFs."""
    pool = get_pool()
    convo_id = str(conversation_id)
    convo = await conv_repo.get_conversation(pool, convo_id, user_id)
    if convo is None:
        raise HTTPException(status_code=404, detail="Conversation not found")

    # Fetch associated documents to clean up vectors and stored PDF objects
    docs = await doc_repo.list_documents_by_conversation(pool, convo_id, user_id)
    for d in docs:
        coll_id = d.get("chroma_collection_id") or str(d["id"])
        await asyncio.to_thread(delete_chroma_collection, coll_id)
        if d.get("storage_path"):
            await asyncio.to_thread(delete_storage_file, d["storage_path"])

    await conv_repo.delete_conversation(pool, convo_id, user_id)


# ── Send a message ────────────────────────────────────────────────────────────

@router.post("/{conversation_id}/messages", response_model=MessageOut)
@limiter.limit("30/minute")
async def send_message(
    request: Request,
    conversation_id: UUID,
    body: MessageCreate,
    user_id: str = Depends(get_current_user),
):
    t_total_start = time.perf_counter()
    pool = get_pool()
    convo_id = str(conversation_id)

    # Collect deduplicated target document IDs (supports single document_id or multi document_ids)
    raw_doc_ids: list[str] = []
    if body.document_ids:
        raw_doc_ids.extend(str(d) for d in body.document_ids)
    if body.document_id:
        raw_doc_ids.append(str(body.document_id))
    target_doc_ids = list(dict.fromkeys(raw_doc_ids))
    if len(target_doc_ids) > _MAX_MULTI_DOC_IDS:
        raise HTTPException(400, f"At most {_MAX_MULTI_DOC_IDS} documents can be queried at once")

    # Fetch conversation + documents (+ recent history for follow-up rewriting) concurrently
    if target_doc_ids:
        convo, history_before, *docs = await asyncio.gather(
            conv_repo.get_conversation(pool, convo_id, user_id),
            msg_repo.list_messages(pool, convo_id, limit=6),
            *(doc_repo.get_document(pool, doc_id, user_id) for doc_id in target_doc_ids),
        )
    else:
        convo = await conv_repo.get_conversation(pool, convo_id, user_id)
        history_before = []
        docs = []

    if convo is None:
        raise HTTPException(status_code=404, detail="Conversation not found")

    # Validate ownership, readiness, and vector-index presence before persisting user message
    valid_docs = []
    if target_doc_ids:
        for doc_id, doc in zip(target_doc_ids, docs):
            if doc is None:
                raise HTTPException(404, f"Document not found: {doc_id}")
            if doc["status"] != "ready":
                raise HTTPException(400, f"Document is not ready yet (status: {doc['status']})")
            coll_id = doc["chroma_collection_id"] or str(doc["id"])
            exists = await asyncio.to_thread(collection_exists, coll_id)
            if not exists:
                logger.warning("[RAG] Missing vector collection %s for ready doc %s", coll_id, doc["id"])
                await doc_repo.update_document_status(
                    pool,
                    str(doc["id"]),
                    "failed",
                    error_message="Vector index missing after restart. Please re-upload this PDF.",
                )
                raise HTTPException(
                    status_code=409,
                    detail=f"Vector index missing for '{doc.get('filename', doc_id)}'. Please re-upload the PDF.",
                )
            valid_docs.append(doc)

    # Persist the user's message immediately after validation passes
    await msg_repo.create_message(pool, convo_id, "user", body.content)

    retrieved_chunks: list[dict] = []

    # ── Document-grounded RAG path (single or multi-document) ─────────────────
    if valid_docs:
        is_multi_doc = len(valid_docs) > 1

        # Rewrite short/referential follow-up queries using recent conversation history
        search_query = await asyncio.to_thread(
            rewrite_query_with_history, body.content, history_before
        )

        # --- Embed query ---
        t_embed_start = time.perf_counter()
        query_vec = await asyncio.to_thread(embed_query, search_query)
        t_embed = time.perf_counter() - t_embed_start

        # --- Retrieve across all target documents in parallel ---
        t_retrieve_start = time.perf_counter()
        per_doc_k = 4 if is_multi_doc else 6

        async def _query_one(doc_row: dict) -> list[dict]:
            coll_id = doc_row["chroma_collection_id"] or str(doc_row["id"])
            hits = await asyncio.to_thread(
                query_collection_hybrid,
                coll_id,
                query_vec,
                search_query,
                top_k=per_doc_k,
                n_candidates=20,
                max_distance=0.85,
            )
            doc_name = doc_row.get("filename") or ""
            doc_id_str = str(doc_row["id"])
            for h in hits:
                h["document_id"] = doc_id_str
                h["document_name"] = doc_name
            return hits

        per_doc_results = await asyncio.gather(*(_query_one(d) for d in valid_docs))

        max_chunks = 8 if is_multi_doc else 6
        if is_multi_doc:
            # Fair merge: reserve the top chunk from each document that had matches
            # so a verbose PDF cannot crowd out other selected PDFs (e.g. Syllabus).
            reserved: list[dict] = []
            overflow: list[dict] = []
            for group in per_doc_results:
                if group:
                    reserved.append(group[0])
                    overflow.extend(group[1:])
            overflow.sort(key=lambda c: (-c.get("rrf_score", 0.0), -c.get("score", 0.0), c.get("distance", 1.0)))
            remaining_slots = max(0, max_chunks - len(reserved))
            retrieved_chunks = reserved + overflow[:remaining_slots]
            retrieved_chunks.sort(key=lambda c: (-c.get("rrf_score", 0.0), -c.get("score", 0.0), c.get("distance", 1.0)))
        else:
            retrieved_chunks = per_doc_results[0][:max_chunks] if per_doc_results else []

        t_retrieve = time.perf_counter() - t_retrieve_start

        logger.info(
            "[RAG] docs=%d | embed=%.3fs | retrieve=%.3fs | chunks_returned=%d | rewritten=%s",
            len(valid_docs),
            t_embed,
            t_retrieve,
            len(retrieved_chunks),
            search_query != body.content,
        )

        # --- Handle "answer not in document" gracefully ---
        if not retrieved_chunks:
            reply_text = (
                "I could not find relevant information in the selected document(s) to answer your question. "
                "Try rephrasing your question or checking that the relevant PDF is selected."
            )
            tokens_used = 0
        else:
            t_llm_start = time.perf_counter()
            reply_text = ""
            tokens_used = 0
            used_visual = False
            visual_pages_count = 0

            # Stage 4: Conditional Visual Retrieval & Vision LLM Reasoning
            # Only runs when the query or top chunks involve diagrams/tables/scans.
            if is_visual_query(body.content, retrieved_chunks):
                doc_by_id = {str(d["id"]): d for d in valid_docs}
                selected_pages = select_visual_pages(retrieved_chunks, max_pages=3)
                pages_by_doc: dict[str, list[int]] = {}
                doc_names: dict[str, str] = {}
                for doc_id_str, doc_name, page_num in selected_pages:
                    pages_by_doc.setdefault(doc_id_str, []).append(page_num)
                    doc_names[doc_id_str] = doc_name

                page_images: list[tuple[str, int, bytes]] = []

                async def _render_doc_pages(d_id: str, p_nums: list[int]) -> list[tuple[str, int, bytes]]:
                    doc_row = doc_by_id.get(d_id)
                    if not doc_row or not doc_row.get("storage_path"):
                        return []
                    pdf_bytes = await asyncio.to_thread(download_storage_file, doc_row["storage_path"])
                    if not pdf_bytes:
                        return []
                    rendered = await asyncio.to_thread(render_pdf_pages_as_jpegs, pdf_bytes, p_nums)
                    return [(doc_names.get(d_id, ""), pno, jpeg) for pno, jpeg in rendered]

                rendered_groups = await asyncio.gather(
                    *(_render_doc_pages(d_id, p_nums) for d_id, p_nums in pages_by_doc.items())
                )
                for grp in rendered_groups:
                    page_images.extend(grp)

                if page_images:
                    visual_pages_count = len(page_images)
                    vision_result = await asyncio.to_thread(
                        generate_visual_rag_answer,
                        body.content,
                        retrieved_chunks,
                        page_images,
                        multi_doc=is_multi_doc,
                        history=history_before,
                        resolved_query=search_query,
                        study_mode=body.study_mode,
                    )
                    if vision_result is not None:
                        reply_text, tokens_used = vision_result
                        used_visual = True

            # Default fast text RAG path (also clean fallback if Vision fails)
            if not used_visual:
                reply_text, tokens_used = await asyncio.to_thread(
                    generate_rag_answer_langchain,
                    body.content,
                    retrieved_chunks,
                    multi_doc=is_multi_doc,
                    history=history_before,
                    resolved_query=search_query,
                    study_mode=body.study_mode,
                )

            t_llm = time.perf_counter() - t_llm_start
            t_total = time.perf_counter() - t_total_start
            logger.info(
                "[RAG] docs=%d | visual=%s | visual_pages=%d | llm=%.3fs | total=%.3fs | tokens=%d",
                len(valid_docs),
                used_visual,
                visual_pages_count,
                t_llm,
                t_total,
                tokens_used,
            )

    # ── Plain chat path (no document) ─────────────────────────────────────────
    else:
        history = await msg_repo.list_messages(pool, convo_id, limit=_MAX_HISTORY_MESSAGES)
        prompt = "\n".join(f"{m['role']}: {m['content']}" for m in history)

        t_llm_start = time.perf_counter()
        reply_text, tokens_used = await asyncio.to_thread(generate_reply, prompt)
        t_llm = time.perf_counter() - t_llm_start

        t_total = time.perf_counter() - t_total_start
        logger.info(
            "[Chat] conv=%s | llm=%.3fs | total=%.3fs | tokens=%d",
            convo_id,
            t_llm,
            t_total,
            tokens_used,
        )

    # Persist assistant reply with retrieved source chunks (if document-grounded)
    assistant_msg = await msg_repo.create_message(
        pool,
        convo_id,
        "assistant",
        reply_text,
        tool_results={"retrieved_chunks": retrieved_chunks} if retrieved_chunks else None,
    )

    # Log token usage asynchronously with a retained task reference
    async def _log_usage_bg():
        try:
            await log_usage_event(pool, user_id, "chat_message", tokens_used)
        except Exception:
            pass

    task = asyncio.create_task(_log_usage_bg())
    _background_tasks.add(task)
    task.add_done_callback(_background_tasks.discard)

    return assistant_msg