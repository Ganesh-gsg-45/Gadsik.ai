-- ============================================================================
-- Migration 001: Supabase pgvector + Full-Text Hybrid Retrieval (RRF)
-- Run in Supabase SQL Editor (staging first, then production).
-- Embedding model: sentence-transformers/all-MiniLM-L6-v2 (384 dims, unit-norm)
-- ============================================================================

-- 1. Enable pgvector extension
create extension if not exists vector;

-- 2. Document chunks table (single source of truth alongside public.documents)
create table if not exists public.document_chunks (
  id uuid primary key default gen_random_uuid(),
  document_id uuid not null references public.documents(id) on delete cascade,
  user_id uuid not null,
  page_number integer not null,
  chunk_index integer not null,
  element_type text not null default 'text', -- text | table | image_summary | ocr
  content text not null,
  embedding vector(384) not null,
  tsv tsvector generated always as (to_tsvector('english', content)) stored,
  metadata jsonb not null default '{}'::jsonb,
  created_at timestamptz not null default now(),
  unique (document_id, chunk_index)
);

-- 3. Indexes (HNSW cosine ANN + GIN full-text + tenant/document filter)
create index if not exists idx_document_chunks_embedding_hnsw
  on public.document_chunks using hnsw (embedding vector_cosine_ops);

create index if not exists idx_document_chunks_tsv_gin
  on public.document_chunks using gin (tsv);

create index if not exists idx_document_chunks_user_doc
  on public.document_chunks (user_id, document_id);

-- 4. Row-Level Security (defense-in-depth multi-tenant isolation)
alter table public.document_chunks enable row level security;

drop policy if exists "Users read own chunks" on public.document_chunks;
create policy "Users read own chunks"
  on public.document_chunks for select
  using (auth.uid() = user_id);

drop policy if exists "Users insert own chunks" on public.document_chunks;
create policy "Users insert own chunks"
  on public.document_chunks for insert
  with check (auth.uid() = user_id);

drop policy if exists "Users delete own chunks" on public.document_chunks;
create policy "Users delete own chunks"
  on public.document_chunks for delete
  using (auth.uid() = user_id);

-- 5. Hybrid Retrieval RPC: Dense (pgvector cosine) + Lexical (tsvector) + RRF
--    Uses FULL OUTER JOIN so pure lexical matches (e.g. BCNF, K-map, 3NF)
--    are NEVER dropped even if dense similarity ranks them low.
create or replace function public.match_document_chunks_hybrid(
  p_user_id uuid,
  p_document_ids uuid[],
  p_query_embedding vector(384),
  p_query_text text,
  p_match_count int default 8,
  p_rrf_k int default 60
)
returns table (
  chunk_id uuid,
  document_id uuid,
  page_number int,
  chunk_index int,
  element_type text,
  content text,
  metadata jsonb,
  dense_score float,
  lexical_rank float,
  rrf_score float,
  retrieval_method text
)
language sql stable as $$
  with dense as (
    select
      c.id,
      c.document_id,
      c.page_number,
      c.chunk_index,
      c.element_type,
      c.content,
      c.metadata,
      (1.0 - (c.embedding <=> p_query_embedding))::float as dense_score,
      row_number() over (order by c.embedding <=> p_query_embedding) as rn
    from public.document_chunks c
    where c.user_id = p_user_id
      and c.document_id = any(p_document_ids)
    order by c.embedding <=> p_query_embedding
    limit greatest(p_match_count * 3, 20)
  ),
  lexical as (
    select
      c.id,
      c.document_id,
      c.page_number,
      c.chunk_index,
      c.element_type,
      c.content,
      c.metadata,
      ts_rank_cd(c.tsv, websearch_to_tsquery('english', p_query_text))::float as lexical_rank,
      row_number() over (
        order by ts_rank_cd(c.tsv, websearch_to_tsquery('english', p_query_text)) desc
      ) as rn
    from public.document_chunks c
    where c.user_id = p_user_id
      and c.document_id = any(p_document_ids)
      and coalesce(trim(p_query_text), '') <> ''
      and c.tsv @@ websearch_to_tsquery('english', p_query_text)
    limit greatest(p_match_count * 3, 20)
  ),
  fused as (
    select
      coalesce(d.id, l.id) as chunk_id,
      coalesce(d.document_id, l.document_id) as document_id,
      coalesce(d.page_number, l.page_number) as page_number,
      coalesce(d.chunk_index, l.chunk_index) as chunk_index,
      coalesce(d.element_type, l.element_type) as element_type,
      coalesce(d.content, l.content) as content,
      coalesce(d.metadata, l.metadata) as metadata,
      coalesce(d.dense_score, 0.0)::float as dense_score,
      coalesce(l.lexical_rank, 0.0)::float as lexical_rank,
      (
        coalesce(1.0 / (p_rrf_k + d.rn), 0.0)
        + coalesce(1.0 / (p_rrf_k + l.rn), 0.0)
      )::float as rrf_score,
      case
        when d.id is not null and l.id is not null then 'hybrid'
        when d.id is not null then 'dense'
        else 'bm25'
      end as retrieval_method
    from dense d
    full outer join lexical l on l.id = d.id
  )
  select
    f.chunk_id,
    f.document_id,
    f.page_number,
    f.chunk_index,
    f.element_type,
    f.content,
    f.metadata,
    f.dense_score,
    f.lexical_rank,
    f.rrf_score,
    f.retrieval_method
  from fused f
  order by f.rrf_score desc, f.dense_score desc
  limit p_match_count;
$$;
