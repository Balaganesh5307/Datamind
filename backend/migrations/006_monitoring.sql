-- DataMind AI - Phase 6 Metric Monitors & Anomaly Alerts Schema
-- Creates: monitors, alerts with RLS on user_id

create table if not exists public.monitors (
    id uuid primary key default gen_random_uuid(),
    user_id uuid not null references auth.users(id) on delete cascade,
    dataset_id uuid not null references public.datasets(id) on delete cascade,
    metric_id uuid not null references public.metric_definitions(id) on delete cascade,
    date_column text not null,
    granularity text not null check (granularity in ('day', 'week', 'month')),
    window_periods integer not null default 8 check (window_periods >= 2),
    z_threshold numeric not null default 3.5 check (z_threshold > 0),
    min_pct_change numeric not null default 10 check (min_pct_change >= 0),
    enabled boolean not null default true,
    created_at timestamptz not null default now(),
    unique (dataset_id, metric_id, granularity)
);

create index if not exists idx_monitors_dataset_id
    on public.monitors (dataset_id);

create index if not exists idx_monitors_user_id
    on public.monitors (user_id);

create table if not exists public.alerts (
    id uuid primary key default gen_random_uuid(),
    monitor_id uuid not null references public.monitors(id) on delete cascade,
    user_id uuid not null references auth.users(id) on delete cascade,
    dataset_version_id uuid not null references public.dataset_versions(id) on delete cascade,
    period_start date not null,
    period_end date not null,
    observed numeric not null,
    expected numeric not null,
    pct_change numeric,
    robust_z numeric,
    direction text not null check (direction in ('up', 'down')),
    message text not null,
    status text not null default 'new' check (status in ('new', 'read', 'dismissed')),
    investigation_run_id uuid references public.analysis_runs(id) on delete set null,
    created_at timestamptz not null default now(),
    unique (monitor_id, dataset_version_id)
);

create index if not exists idx_alerts_user_status_created
    on public.alerts (user_id, status, created_at desc);

alter table public.monitors enable row level security;
alter table public.alerts enable row level security;

-- Monitors RLS policies
drop policy if exists "Users can select own monitors" on public.monitors;
create policy "Users can select own monitors"
    on public.monitors for select
    to authenticated
    using (auth.uid() = user_id);

drop policy if exists "Users can insert own monitors" on public.monitors;
create policy "Users can insert own monitors"
    on public.monitors for insert
    to authenticated
    with check (auth.uid() = user_id);

drop policy if exists "Users can update own monitors" on public.monitors;
create policy "Users can update own monitors"
    on public.monitors for update
    to authenticated
    using (auth.uid() = user_id)
    with check (auth.uid() = user_id);

drop policy if exists "Users can delete own monitors" on public.monitors;
create policy "Users can delete own monitors"
    on public.monitors for delete
    to authenticated
    using (auth.uid() = user_id);

-- Alerts RLS policies
drop policy if exists "Users can select own alerts" on public.alerts;
create policy "Users can select own alerts"
    on public.alerts for select
    to authenticated
    using (auth.uid() = user_id);

drop policy if exists "Users can insert own alerts" on public.alerts;
create policy "Users can insert own alerts"
    on public.alerts for insert
    to authenticated
    with check (auth.uid() = user_id);

drop policy if exists "Users can update own alerts" on public.alerts;
create policy "Users can update own alerts"
    on public.alerts for update
    to authenticated
    using (auth.uid() = user_id)
    with check (auth.uid() = user_id);

drop policy if exists "Users can delete own alerts" on public.alerts;
create policy "Users can delete own alerts"
    on public.alerts for delete
    to authenticated
    using (auth.uid() = user_id);
