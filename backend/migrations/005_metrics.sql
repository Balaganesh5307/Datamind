-- DataMind AI - Phase 5 Metric Definitions Schema
-- Creates: metric_definitions table with unique (dataset_id, name) and RLS on user_id

create table if not exists public.metric_definitions (
    id uuid primary key default gen_random_uuid(),
    user_id uuid not null references auth.users(id) on delete cascade,
    dataset_id uuid not null references public.datasets(id) on delete cascade,
    name text not null,
    description text not null default '',
    definition_json jsonb not null,
    created_at timestamptz not null default now(),
    updated_at timestamptz not null default now(),
    unique (dataset_id, name)
);

create index if not exists idx_metric_definitions_dataset_id
    on public.metric_definitions (dataset_id);

alter table public.metric_definitions enable row level security;

drop policy if exists "Users can select own metric definitions" on public.metric_definitions;
create policy "Users can select own metric definitions"
    on public.metric_definitions for select
    to authenticated
    using (auth.uid() = user_id);

drop policy if exists "Users can insert own metric definitions" on public.metric_definitions;
create policy "Users can insert own metric definitions"
    on public.metric_definitions for insert
    to authenticated
    with check (auth.uid() = user_id);

drop policy if exists "Users can update own metric definitions" on public.metric_definitions;
create policy "Users can update own metric definitions"
    on public.metric_definitions for update
    to authenticated
    using (auth.uid() = user_id)
    with check (auth.uid() = user_id);

drop policy if exists "Users can delete own metric definitions" on public.metric_definitions;
create policy "Users can delete own metric definitions"
    on public.metric_definitions for delete
    to authenticated
    using (auth.uid() = user_id);
