-- DataMind AI - Phase 3 AI Analyst Schema
-- Creates: conversations, analysis_runs with RLS policies

create table if not exists public.conversations (
    id uuid primary key default gen_random_uuid(),
    user_id uuid not null references auth.users(id) on delete cascade,
    dataset_version_id uuid not null references public.dataset_versions(id) on delete cascade,
    created_at timestamptz not null default now()
);

create index if not exists idx_conversations_user_id
    on public.conversations (user_id, created_at desc);

create index if not exists idx_conversations_version_id
    on public.conversations (dataset_version_id);

create table if not exists public.analysis_runs (
    id uuid primary key default gen_random_uuid(),
    conversation_id uuid not null references public.conversations(id) on delete cascade,
    question text not null,
    generated_sql text,
    result_json jsonb,
    answer_text text,
    verification_status text,
    verification_json jsonb,
    evidence_json jsonb,
    error text,
    duration_ms integer,
    created_at timestamptz not null default now()
);

create index if not exists idx_analysis_runs_conversation_id
    on public.analysis_runs (conversation_id, created_at asc);

alter table public.conversations enable row level security;
alter table public.analysis_runs enable row level security;

-- Conversations policies
drop policy if exists "Users can select own conversations" on public.conversations;
create policy "Users can select own conversations"
    on public.conversations for select
    to authenticated
    using (auth.uid() = user_id);

drop policy if exists "Users can insert own conversations" on public.conversations;
create policy "Users can insert own conversations"
    on public.conversations for insert
    to authenticated
    with check (auth.uid() = user_id);

drop policy if exists "Users can delete own conversations" on public.conversations;
create policy "Users can delete own conversations"
    on public.conversations for delete
    to authenticated
    using (auth.uid() = user_id);

-- Analysis runs policies (scoped through parent conversation)
drop policy if exists "Users can select own analysis runs" on public.analysis_runs;
create policy "Users can select own analysis runs"
    on public.analysis_runs for select
    to authenticated
    using (
        exists (
            select 1
            from public.conversations c
            where c.id = analysis_runs.conversation_id
              and c.user_id = auth.uid()
        )
    );

drop policy if exists "Users can insert own analysis runs" on public.analysis_runs;
create policy "Users can insert own analysis runs"
    on public.analysis_runs for insert
    to authenticated
    with check (
        exists (
            select 1
            from public.conversations c
            where c.id = analysis_runs.conversation_id
              and c.user_id = auth.uid()
        )
    );

drop policy if exists "Users can delete own analysis runs" on public.analysis_runs;
create policy "Users can delete own analysis runs"
    on public.analysis_runs for delete
    to authenticated
    using (
        exists (
            select 1
            from public.conversations c
            where c.id = analysis_runs.conversation_id
              and c.user_id = auth.uid()
        )
    );
