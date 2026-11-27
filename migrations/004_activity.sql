-- Phase 4. Apply after 003_characters.sql.
begin;

create table public.activity_sessions (
    id uuid primary key,
    device_id text not null check (length(trim(device_id)) between 1 and 120),
    started_at timestamptz not null,
    ended_at timestamptz not null,
    active_seconds integer not null default 0 check (active_seconds >= 0),
    idle_seconds integer not null default 0 check (idle_seconds >= 0),
    created_at timestamptz not null default now(),
    check (ended_at >= started_at)
);
create index activity_sessions_start on public.activity_sessions(started_at desc);

create table public.daily_activity_summaries (
    local_date date not null,
    timezone text not null default 'UTC',
    active_seconds integer not null default 0 check (active_seconds >= 0),
    idle_seconds integer not null default 0 check (idle_seconds >= 0),
    session_count integer not null default 0 check (session_count >= 0),
    updated_at timestamptz not null default now(),
    primary key (local_date)
);
create index daily_activity_date on public.daily_activity_summaries(local_date desc);

alter table public.activity_sessions enable row level security;
alter table public.daily_activity_summaries enable row level security;
revoke all on public.activity_sessions, public.daily_activity_summaries from anon, authenticated;
grant select, insert on public.activity_sessions to authenticated;
grant select, insert, update on public.daily_activity_summaries to authenticated;
-- This database is provisioned for one user. Database access is the ownership boundary.
create policy activity_sessions_authenticated on public.activity_sessions for all to authenticated
    using (true) with check (true);
create policy daily_activity_authenticated on public.daily_activity_summaries for all to authenticated
    using (true) with check (true);

insert into public.companion_schema_migrations(version) values (4);
commit;
