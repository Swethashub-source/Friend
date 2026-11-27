-- Phase 2. Apply after 001_foundation.sql in the same Supabase project.
begin;

create table public.reminder_templates (
    id uuid primary key default gen_random_uuid(),
    category_id uuid not null references public.categories(id),
    title text not null check (length(trim(title)) between 1 and 160),
    description text not null default '' check (length(description) <= 4000),
    message text not null check (length(trim(message)) between 1 and 1000),
    tags text[] not null default '{}',
    priority text not null default 'basic' check (priority in ('basic', 'important')),
    scheduling_mode text not null check (scheduling_mode in ('active_use', 'fixed_time')),
    interval_minutes integer check (interval_minutes between 1 and 1440),
    scheduled_time time,
    recurrence text not null default 'once' check (recurrence in ('once', 'daily', 'weekly')),
    weekdays smallint[] not null default '{}',
    timezone text not null default 'UTC',
    start_date date,
    end_date date,
    snooze_minutes integer not null default 10 check (snooze_minutes between 1 and 1440),
    enabled boolean not null default true,
    created_at timestamptz not null default now(),
    updated_at timestamptz not null default now(),
    check (end_date is null or start_date is null or end_date >= start_date),
    check ((scheduling_mode = 'active_use' and interval_minutes is not null)
        or (scheduling_mode = 'fixed_time' and scheduled_time is not null))
);
create index reminder_templates_enabled on public.reminder_templates(enabled);
create index reminder_templates_category on public.reminder_templates(category_id);

create table public.reminder_occurrences (
    id uuid primary key default gen_random_uuid(),
    template_id uuid not null references public.reminder_templates(id) on delete cascade,
    occurrence_key text not null,
    scheduled_for timestamptz not null,
    due_at timestamptz not null,
    status text not null default 'pending'
        check (status in ('pending', 'acknowledged', 'completed', 'missed', 'skipped', 'snoozed')),
    notified_at timestamptz,
    acknowledged_at timestamptz,
    completed_at timestamptz,
    snooze_count integer not null default 0 check (snooze_count >= 0),
    created_at timestamptz not null default now(),
    unique (occurrence_key)
);
create index reminder_occurrences_due on public.reminder_occurrences(due_at, status);
create index reminder_occurrences_template on public.reminder_occurrences(template_id);

create table public.task_history (
    id uuid primary key default gen_random_uuid(),
    occurrence_id uuid not null references public.reminder_occurrences(id) on delete cascade,
    action text not null check (action in ('created', 'notified', 'acknowledged', 'completed', 'missed', 'skipped', 'snoozed')),
    client_operation_id uuid not null,
    metadata jsonb not null default '{}'::jsonb check (jsonb_typeof(metadata) = 'object'),
    created_at timestamptz not null default now(),
    unique (client_operation_id)
);
create index task_history_created on public.task_history(created_at desc);

create trigger reminder_templates_updated_at before update on public.reminder_templates
    for each row execute function public.companion_updated_at();

alter table public.reminder_templates enable row level security;
alter table public.reminder_occurrences enable row level security;
alter table public.task_history enable row level security;
revoke all on public.reminder_templates, public.reminder_occurrences, public.task_history from anon, authenticated;
grant select, insert, update, delete on public.reminder_templates to authenticated;
grant select, insert, update on public.reminder_occurrences to authenticated;
grant select, insert on public.task_history to authenticated;
-- This database is provisioned for one user. Database access is the ownership boundary.
create policy reminder_templates_authenticated on public.reminder_templates for all to authenticated
    using (true) with check (true);
create policy reminder_occurrences_authenticated on public.reminder_occurrences for all to authenticated
    using (true) with check (true);
create policy task_history_authenticated on public.task_history for all to authenticated
    using (true) with check (true);

insert into public.companion_schema_migrations(version) values (2);
commit;
