-- DataMind AI - Phase 1 Initial Schema
-- Creates: datasets, dataset_versions, RLS policies, and private 'datasets' storage bucket

-- 1. Tables
create table if not exists public.datasets (
    id uuid primary key default gen_random_uuid(),
    user_id uuid not null references auth.users(id) on delete cascade,
    name text not null,
    created_at timestamptz not null default now()
);

create index if not exists idx_datasets_user_id on public.datasets (user_id);

create table if not exists public.dataset_versions (
    id uuid primary key default gen_random_uuid(),
    dataset_id uuid not null references public.datasets(id) on delete cascade,
    version_no integer not null check (version_no > 0),
    storage_path text not null unique,
    row_count integer not null check (row_count >= 0),
    column_count integer not null check (column_count >= 0),
    schema_json jsonb not null default '[]'::jsonb,
    created_at timestamptz not null default now(),
    unique (dataset_id, version_no)
);

create index if not exists idx_dataset_versions_dataset_id on public.dataset_versions (dataset_id);

-- 2. Row Level Security (RLS)
alter table public.datasets enable row level security;
alter table public.dataset_versions enable row level security;

-- Datasets policies: users can only read/write their own rows
drop policy if exists "Users can select own datasets" on public.datasets;
create policy "Users can select own datasets"
    on public.datasets for select
    to authenticated
    using (auth.uid() = user_id);

drop policy if exists "Users can insert own datasets" on public.datasets;
create policy "Users can insert own datasets"
    on public.datasets for insert
    to authenticated
    with check (auth.uid() = user_id);

drop policy if exists "Users can update own datasets" on public.datasets;
create policy "Users can update own datasets"
    on public.datasets for update
    to authenticated
    using (auth.uid() = user_id)
    with check (auth.uid() = user_id);

drop policy if exists "Users can delete own datasets" on public.datasets;
create policy "Users can delete own datasets"
    on public.datasets for delete
    to authenticated
    using (auth.uid() = user_id);

-- Dataset versions policies: users can only read/write versions belonging to their own datasets
drop policy if exists "Users can select own dataset versions" on public.dataset_versions;
create policy "Users can select own dataset versions"
    on public.dataset_versions for select
    to authenticated
    using (
        exists (
            select 1 from public.datasets d
            where d.id = dataset_versions.dataset_id
              and d.user_id = auth.uid()
        )
    );

drop policy if exists "Users can insert own dataset versions" on public.dataset_versions;
create policy "Users can insert own dataset versions"
    on public.dataset_versions for insert
    to authenticated
    with check (
        exists (
            select 1 from public.datasets d
            where d.id = dataset_versions.dataset_id
              and d.user_id = auth.uid()
        )
    );

drop policy if exists "Users can delete own dataset versions" on public.dataset_versions;
create policy "Users can delete own dataset versions"
    on public.dataset_versions for delete
    to authenticated
    using (
        exists (
            select 1 from public.datasets d
            where d.id = dataset_versions.dataset_id
              and d.user_id = auth.uid()
        )
    );

-- 3. Private Storage bucket 'datasets' with per-user path policy:
--    Path format: user_id/dataset_id/version_no/filename
insert into storage.buckets (id, name, public)
values ('datasets', 'datasets', false)
on conflict (id) do update set public = false;

drop policy if exists "Users can read own dataset files" on storage.objects;
create policy "Users can read own dataset files"
    on storage.objects for select
    to authenticated
    using (
        bucket_id = 'datasets'
        and (storage.foldername(name))[1] = auth.uid()::text
    );

drop policy if exists "Users can upload own dataset files" on storage.objects;
create policy "Users can upload own dataset files"
    on storage.objects for insert
    to authenticated
    with check (
        bucket_id = 'datasets'
        and (storage.foldername(name))[1] = auth.uid()::text
    );

drop policy if exists "Users can delete own dataset files" on storage.objects;
create policy "Users can delete own dataset files"
    on storage.objects for delete
    to authenticated
    using (
        bucket_id = 'datasets'
        and (storage.foldername(name))[1] = auth.uid()::text
    );
