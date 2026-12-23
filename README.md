# RAG Based Chatbot — BTech Student Study Copilot

A security-hardened, citation-backed **Multimodal Hybrid RAG** platform built for BTech and college students to study from syllabi, lecture notes, textbooks, scanned notes, and past year question papers (PYQs).

---

## Key Features

- **Structure-Aware Chunking**: Preserves fenced code blocks (including internal blank lines), splits oversized Markdown tables by row with repeated headers, and respects the embedding model's token limit (`all-MiniLM-L6-v2`).
- **Hybrid Search (BM25 + Dense + RRF)**: Okapi BM25 lexical search fused with dense cosine similarity via Reciprocal Rank Fusion (`FULL OUTER` union) so exact BTech acronyms (`BCNF`, `3NF`, `K-map`, `Bellman-Ford`) are never dropped.
- **Multi-Document RAG & Citations**: Query up to 5 PDFs together with fair per-document merging, follow-up query rewriting, and `(Source: filename, Page X)` citations.
- **Conditional Visual Retrieval & Vision RAG**: Renders up to 3 cited PDF pages on demand for diagrams, circuits, flowcharts, and tables using Gemini 2.5 Flash Vision — zero extra Vision cost/latency on text-only queries.
- **Multimodal OCR Ingestion**: PyMuPDF text/table extraction + Gemini Vision image summaries + OCR fallback for scanned/handwritten pages.
- **BTech Exam Answer & Active Study Modes**: Toggle `Normal | 2M | 5M | 10M | Quiz` (MCQs + Viva questions + Answer Key) right in the chat toolbar.
- **PYQ Analyzer**: Cross-reference 1–5 PYQ PDFs against an optional Syllabus PDF to rank repeated/high-weightage topics and get an 80/20 revision plan.
- **Supabase `pgvector` Ready**: Includes versioned SQL migration (`backend/migrations/001_pgvector_hybrid.sql`) and switchable adapter (`VECTOR_STORE_BACKEND=chroma|pgvector`).
- **Security Hardening**: Supabase ES256 JWT verification with negative token cache, verified-`sub` rate limiting, strict CORS, UUID validation, `%PDF` magic-byte checks, input size bounds, sanitized errors, and storage cleanup on delete.

---

## Tech Stack

- **Backend**: Python 3.11+, FastAPI, ChromaDB / Supabase `pgvector`, Sentence-Transformers (`all-MiniLM-L6-v2`), PyMuPDF, Pillow, Pandas, LangChain, Supabase (Auth, Postgres, Storage)
- **LLMs**: Groq (`openai/gpt-oss-120b` + `llama-3.1-8b-instant`) / Google Gemini 2.5 Flash (Text & Vision)
- **Frontend**: React 19, TypeScript, Vite, React Markdown, Lucide Icons

---

## Quick Start

### 1. Backend Setup
```powershell
cd backend
python -m venv venv
venv\Scripts\activate
pip install -r requirements.txt
uvicorn app.main:app --reload --port 8000
```

### 2. Frontend Setup
```powershell
cd frontend
npm install
npm run dev
```

### 3. Optional Environment Variables
| Variable | Default | Description |
|---|---|---|
| `ALLOWED_ORIGINS` | localhost only | Comma-separated CORS origins for production |
| `TRUST_PROXY_HEADERS` | `false` | Trust `X-Forwarded-For` for unauthenticated rate limiting |
| `VECTOR_STORE_BACKEND` | `chroma` | `chroma` or `pgvector` (after running `backend/migrations/001_pgvector_hybrid.sql`) |
| `VECTOR_STORE_DUAL_WRITE` | `false` | Dual-write chunks to both ChromaDB and `pgvector` during migration |

---

## Testing & Evaluation

```powershell
# Run full backend regression suite (Stages 1-4, Study Modes, PYQ Analyzer, RAG Eval)
pytest backend/tests/ -v

# Run standalone offline RAG evaluation harness (Hit Rate@k, MRR, Keyword Recall)
cd backend
python -m eval.rag_eval

# Verify frontend TypeScript & production bundle
npm --prefix frontend run build
```
