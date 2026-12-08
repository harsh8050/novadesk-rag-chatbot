-- NovaDesk vector table for Supabase / Postgres + pgvector.
-- NovaDesk also creates this automatically on start-up (VECTOR_STORE=pgvector),
-- sized to the active embedding model. Run it by hand if your database user
-- cannot create extensions (Supabase: Database -> Extensions -> enable "vector").
--
-- Dimension: 1536 = OpenAI text-embedding-3-small. Use 1024 for the local demo embeddings.

create extension if not exists vector;

create table if not exists novadesk_chunks (
    chunk_id    text primary key,
    document_id text not null,
    content     text not null,
    metadata    jsonb not null default '{}'::jsonb,
    embedding   vector(1536) not null,
    created_at  timestamptz not null default now()
);

create index if not exists novadesk_chunks_document_idx on novadesk_chunks (document_id);
create index if not exists novadesk_chunks_embedding_idx
    on novadesk_chunks using hnsw (embedding vector_cosine_ops);

-- Similarity search as an RPC, so Supabase clients and the n8n Supabase node can query it too:
--   select * from match_novadesk_chunks('[...]'::vector, 5);
create or replace function match_novadesk_chunks(query_embedding vector, match_count int default 5)
returns table (chunk_id text, document_id text, content text, metadata jsonb, similarity float)
language sql stable
as $$
    select c.chunk_id, c.document_id, c.content, c.metadata,
           1 - (c.embedding <=> query_embedding) as similarity
    from novadesk_chunks c
    order by c.embedding <=> query_embedding
    limit match_count;
$$;
