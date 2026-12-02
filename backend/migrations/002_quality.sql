-- DataMind AI - Phase 2 Data Profiling & Quality Schema
-- Creates: quality_reports table with RLS policies

create table if not exists public.quality_reports (
    id uuid primary key default gen_random_uuid(),
    dataset_version_id uuid not null references public.dataset_versions(id) on delete cascade,
    overall_score double precision not null check (overall_score >= 0 and overall_score <= 1),
    metrics_json jsonb not null default '{}'::jsonb,
    issues_json jsonb not null default '[]'::jsonb,
    config_json jsonb not null default '{}'::jsonb,
    created_at timestamptz not null default now()
);

create index if not exists idx_quality_reports_version_id
    on public.quality_reports (dataset_version_id, created_at desc);

alter table public.quality_reports enable row level security;

drop policy if exists "Users can select own quality reports" on public.quality_reports;
create policy "Users can select own quality reports"
    on public.quality_reports for select
    to authenticated
    using (
        exists (
            select 1
            from public.dataset_versions dv
            join public.datasets d on d.id = dv.dataset_id
            where dv.id = quality_reports.dataset_version_id
              and d.user_id = auth.uid()
        )
    );

drop policy if exists "Users can insert own quality reports" on public.quality_reports;
create policy "Users can insert own quality reports"
    on public.quality_reports for insert
    to authenticated
    with check (
        exists (
            select 1
            from public.dataset_versions dv
            join public.datasets d on d.id = dv.dataset_id
            where dv.id = quality_reports.dataset_version_id
              and d.user_id = auth.uid()
        )
    );

drop policy if exists "Users can delete own quality reports" on public.quality_reports;
create policy "Users can delete own quality reports"
    on public.quality_reports for delete
    to authenticated
    using (
        exists (
            select 1
            from public.dataset_versions dv
            join public.datasets d on d.id = dv.dataset_id
            where dv.id = quality_reports.dataset_version_id
              and d.user_id = auth.uid()
        )
    );
