-- Net.ai Cloud Database Schema & pgvector Migration for Supabase
-- Run this in the Supabase SQL Editor (or via `supabase db push`).

-- 1. Enable pgvector extension for RAG embeddings
CREATE EXTENSION IF NOT EXISTS vector;
CREATE EXTENSION IF NOT EXISTS pgcrypto;

-- 2. Course Knowledge Base Vectors (replaces local ChromaDB)
-- Gemini gemini-embedding-001 configured with output_dimensionality=768.
CREATE TABLE IF NOT EXISTS public.knowledge_chunks (
    id TEXT PRIMARY KEY,
    source TEXT NOT NULL,
    page INTEGER NOT NULL DEFAULT 1,
    chunk_index INTEGER NOT NULL DEFAULT 0,
    content TEXT NOT NULL,
    embedding VECTOR(768) NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

DROP INDEX IF EXISTS public.idx_knowledge_chunks_embedding;
CREATE INDEX IF NOT EXISTS idx_knowledge_chunks_embedding
    ON public.knowledge_chunks
    USING hnsw (embedding vector_cosine_ops);

CREATE INDEX IF NOT EXISTS idx_knowledge_chunks_source
    ON public.knowledge_chunks (source);

-- Similarity search RPC function called by FastAPI backend
CREATE OR REPLACE FUNCTION public.match_knowledge_chunks(
    query_embedding VECTOR(768),
    match_count INT DEFAULT 4,
    similarity_threshold FLOAT DEFAULT 0.35
)
RETURNS TABLE (
    id TEXT,
    source TEXT,
    page INTEGER,
    content TEXT,
    similarity FLOAT
)
LANGUAGE SQL
STABLE
AS $$
    SELECT
        kc.id,
        kc.source,
        kc.page,
        kc.content,
        1 - (kc.embedding <=> query_embedding) AS similarity
    FROM public.knowledge_chunks kc
    WHERE 1 - (kc.embedding <=> query_embedding) >= similarity_threshold
    ORDER BY kc.embedding <=> query_embedding
    LIMIT match_count;
$$;

-- 3. Per-User Chat History
CREATE TABLE IF NOT EXISTS public.chat_messages (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID NOT NULL REFERENCES auth.users(id) ON DELETE CASCADE,
    role TEXT NOT NULL CHECK (role IN ('user', 'assistant')),
    content TEXT NOT NULL,
    sources_json JSONB NOT NULL DEFAULT '[]'::jsonb,
    image_urls_json JSONB NOT NULL DEFAULT '[]'::jsonb,
    video_urls_json JSONB NOT NULL DEFAULT '[]'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_chat_messages_user_created
    ON public.chat_messages (user_id, created_at ASC);

-- 4. Per-User Quiz Attempts & Scores
CREATE TABLE IF NOT EXISTS public.quiz_attempts (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID NOT NULL REFERENCES auth.users(id) ON DELETE CASCADE,
    topic TEXT NOT NULL,
    difficulty TEXT NOT NULL,
    language TEXT NOT NULL DEFAULT 'en',
    total_questions INTEGER NOT NULL,
    score INTEGER,
    questions_json JSONB NOT NULL,
    answers_json JSONB DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_quiz_attempts_user_created
    ON public.quiz_attempts (user_id, created_at DESC);

-- 5. Background Video Generation Jobs (per-user daily quota + polling)
CREATE TABLE IF NOT EXISTS public.video_jobs (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID NOT NULL REFERENCES auth.users(id) ON DELETE CASCADE,
    topic TEXT NOT NULL,
    title TEXT,
    language TEXT NOT NULL DEFAULT 'en',
    status TEXT NOT NULL DEFAULT 'queued'
        CHECK (status IN ('queued', 'processing', 'completed', 'failed')),
    progress INTEGER NOT NULL DEFAULT 0 CHECK (progress >= 0 AND progress <= 100),
    video_url TEXT,
    storage_path TEXT,
    duration_seconds DOUBLE PRECISION DEFAULT 0,
    timeline_json JSONB DEFAULT '[]'::jsonb,
    error_message TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_video_jobs_user_created
    ON public.video_jobs (user_id, created_at DESC);

CREATE INDEX IF NOT EXISTS idx_video_jobs_status
    ON public.video_jobs (status);

-- 6. Shared Response Cache (protects shared Gemini free-tier quota)
CREATE TABLE IF NOT EXISTS public.response_cache (
    cache_key TEXT PRIMARY KEY,
    query_preview TEXT NOT NULL,
    language TEXT NOT NULL DEFAULT 'en',
    model_used TEXT NOT NULL,
    answer TEXT NOT NULL,
    sources_json JSONB NOT NULL DEFAULT '[]'::jsonb,
    image_urls_json JSONB NOT NULL DEFAULT '[]'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    expires_at TIMESTAMPTZ NOT NULL DEFAULT (NOW() + INTERVAL '7 days')
);

CREATE INDEX IF NOT EXISTS idx_response_cache_expires
    ON public.response_cache (expires_at);

-- 7. Per-User Rate Limit Sliding Window Log (distributed across Cloud Run instances)
CREATE TABLE IF NOT EXISTS public.rate_limit_events (
    id BIGSERIAL PRIMARY KEY,
    user_id UUID NOT NULL REFERENCES auth.users(id) ON DELETE CASCADE,
    endpoint TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_rate_limit_user_time
    ON public.rate_limit_events (user_id, created_at DESC);

-- 8. Row-Level Security (RLS)
ALTER TABLE public.knowledge_chunks ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.chat_messages ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.quiz_attempts ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.video_jobs ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.response_cache ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.rate_limit_events ENABLE ROW LEVEL SECURITY;

-- Policies for authenticated users (backend uses service_role key for server ops,
-- while RLS also protects direct DB access by user JWT)
CREATE POLICY "Users can read own chat messages"
    ON public.chat_messages FOR SELECT
    USING (auth.uid() = user_id);

CREATE POLICY "Users can insert own chat messages"
    ON public.chat_messages FOR INSERT
    WITH CHECK (auth.uid() = user_id);

CREATE POLICY "Users can delete own chat messages"
    ON public.chat_messages FOR DELETE
    USING (auth.uid() = user_id);

CREATE POLICY "Users can read own quiz attempts"
    ON public.quiz_attempts FOR SELECT
    USING (auth.uid() = user_id);

CREATE POLICY "Users can read own video jobs"
    ON public.video_jobs FOR SELECT
    USING (auth.uid() = user_id);

-- 9. Storage Bucket Creation (for diagrams & videos)
INSERT INTO storage.buckets (id, name, public)
VALUES ('netai-media', 'netai-media', true)
ON CONFLICT (id) DO NOTHING;

CREATE POLICY "Public read access for netai-media"
    ON storage.objects FOR SELECT
    USING (bucket_id = 'netai-media');
