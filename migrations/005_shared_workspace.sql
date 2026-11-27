-- Apply after 001-004. Back up first. Never expose the old policies to multiple users.
-- Existing unowned data is assigned ONLY when exactly one profile exists.
-- Ambiguous ownership aborts the entire migration rather than guessing or deleting data.
begin;

do $$
declare t text; owner_id uuid; owners integer; has_rows boolean;
begin
    select count(*) into owners from public.profiles;
    select id into owner_id from public.profiles limit 1;
    foreach t in array array['categories','reminder_templates','reminder_occurrences',
        'task_history','character_profiles','activity_sessions','daily_activity_summaries'] loop
        execute format('select exists(select 1 from public.%I)', t) into has_rows;
        if has_rows and owners <> 1 then
            raise exception 'Cannot assign existing % rows: expected exactly one profile; found %', t, owners;
        end if;
        execute format('alter table public.%I add column user_id uuid references public.profiles(id) on delete cascade', t);
        execute format('update public.%I set user_id = $1', t) using owner_id;
        execute format('alter table public.%I alter column user_id set not null', t);
        execute format('alter table public.%I alter column user_id set default auth.uid()', t);
        execute format('create index %I on public.%I(user_id)', t || '_owner', t);
    end loop;
end $$;

drop policy categories_authenticated on public.categories;
drop policy reminder_templates_authenticated on public.reminder_templates;
drop policy reminder_occurrences_authenticated on public.reminder_occurrences;
drop policy task_history_authenticated on public.task_history;
drop policy character_profiles_authenticated on public.character_profiles;
drop policy activity_sessions_authenticated on public.activity_sessions;
drop policy daily_activity_authenticated on public.daily_activity_summaries;

do $$
declare t text;
begin
    foreach t in array array['categories','reminder_templates','reminder_occurrences',
        'task_history','character_profiles','activity_sessions','daily_activity_summaries'] loop
        execute format('create policy owner_only on public.%I for all to authenticated
            using (user_id = (select auth.uid())) with check (user_id = (select auth.uid()))', t);
    end loop;
end $$;

-- Uniqueness is scoped to a user, not to the whole deployment.
drop index public.categories_name;
alter table public.categories drop constraint categories_seed_key_key;
create unique index categories_name on public.categories(user_id, lower(trim(name)));
alter table public.categories add unique(user_id, seed_key), add unique(user_id, id);
drop index public.character_one_default_per_database;
create unique index character_one_default_per_user on public.character_profiles(user_id) where is_default;
alter table public.daily_activity_summaries drop constraint daily_activity_summaries_pkey;
alter table public.daily_activity_summaries add primary key(user_id, local_date);
alter table public.reminder_occurrences drop constraint reminder_occurrences_occurrence_key_key;
alter table public.reminder_occurrences add unique(user_id, occurrence_key), add unique(user_id, id);
alter table public.task_history drop constraint task_history_client_operation_id_key;
alter table public.task_history add unique(user_id, client_operation_id);
alter table public.reminder_templates add unique(user_id, id);

-- Composite FKs prevent attaching your reminder/history to someone else's parent row.
alter table public.reminder_templates drop constraint reminder_templates_category_id_fkey;
alter table public.reminder_templates add foreign key(user_id, category_id)
    references public.categories(user_id, id);
alter table public.reminder_occurrences drop constraint reminder_occurrences_template_id_fkey;
alter table public.reminder_occurrences add foreign key(user_id, template_id)
    references public.reminder_templates(user_id, id) on delete cascade;
alter table public.task_history drop constraint task_history_occurrence_id_fkey;
alter table public.task_history add foreign key(user_id, occurrence_id)
    references public.reminder_occurrences(user_id, id) on delete cascade;

-- Registration information is visible to the account owner and trusted administrators only.
alter table public.profiles add column email text not null default '';
insert into public.profiles(id, email, display_name)
select id, coalesce(email,''), left(coalesce(raw_user_meta_data->>'display_name',''),100)
from auth.users on conflict(id) do update set email = excluded.email;
create function public.companion_auth_profile() returns trigger
language plpgsql security definer set search_path = '' as $$
begin
    insert into public.profiles(id, email, display_name)
    values(new.id, coalesce(new.email,''), left(coalesce(new.raw_user_meta_data->>'display_name',''),100))
    on conflict(id) do update set email = excluded.email;
    return new;
end $$;
revoke all on function public.companion_auth_profile() from public, anon, authenticated;
create trigger companion_auth_profile after insert or update of email on auth.users
    for each row execute function public.companion_auth_profile();
-- Email is maintained by Auth, not by an editable profile request.
revoke insert, update, delete on public.profiles from authenticated;
grant update(display_name, timezone, preferences) on public.profiles to authenticated;

create or replace function public.bootstrap_companion() returns void
language plpgsql security invoker set search_path = '' as $$
begin
    if auth.uid() is null then raise exception 'Authentication required'; end if;
    insert into public.categories(user_id, name, icon, colour, seed_key)
    select auth.uid(), seed.name, seed.icon, seed.colour, seed.seed_key from (values
        ('Personal','person','#7C83D4','personal'), ('Office','briefcase','#4B93CB','office'),
        ('Study','book','#B38C50','study'), ('Health','heart','#5E9D89','health'),
        ('Fitness','activity','#D4826C','fitness'), ('Projects','layers','#9571B8','projects'),
        ('Finance','wallet','#6C9770','finance'), ('Other','folder','#7D8C9B','other')
    ) as seed(name,icon,colour,seed_key) on conflict do nothing;
end $$;

create table public.device_registrations (
    user_id uuid primary key references public.profiles(id) on delete cascade,
    installation_id uuid not null unique,
    device_label text not null check(length(device_label) between 1 and 80),
    registered_at timestamptz not null default now(),
    last_seen_at timestamptz not null default now()
);
alter table public.device_registrations enable row level security;
revoke all on public.device_registrations from anon, authenticated;
grant select on public.device_registrations to authenticated;
create policy owner_only on public.device_registrations for select to authenticated
    using(user_id = (select auth.uid()));
create function public.register_companion_device(p_installation_id uuid, p_label text)
returns void language plpgsql security definer set search_path = '' as $$
begin
    if auth.uid() is null then raise exception 'Authentication required'; end if;
    insert into public.device_registrations(user_id, installation_id, device_label)
    values(auth.uid(), p_installation_id, left(trim(p_label),80))
    on conflict(user_id) do update set last_seen_at = now()
        where device_registrations.installation_id = excluded.installation_id;
    if not found then raise exception 'Account already registered on another installation'; end if;
end $$;
revoke all on function public.register_companion_device(uuid,text) from public, anon;
grant execute on function public.register_companion_device(uuid,text) to authenticated;

-- Reads remain owner-scoped; new activity must come from the registered installation.
drop policy owner_only on public.activity_sessions;
create policy activity_owner_read on public.activity_sessions for select to authenticated
    using(user_id = (select auth.uid()));
create policy activity_registered_insert on public.activity_sessions for insert to authenticated
    with check(user_id = (select auth.uid()) and exists (
        select 1 from public.device_registrations d
        where d.user_id = (select auth.uid()) and d.installation_id::text = device_id
    ));

-- Atomic action + history. A retry cannot complete the same occurrence twice.
create function public.act_on_occurrence(p_id uuid, p_status text) returns void
language plpgsql security invoker set search_path = '' as $$
begin
    if p_status not in ('acknowledged','completed','missed','skipped') then
        raise exception 'Invalid status';
    end if;
    update public.reminder_occurrences set status = p_status,
        acknowledged_at = case when p_status = 'acknowledged' then now() else acknowledged_at end,
        completed_at = case when p_status = 'completed' then now() else completed_at end
    where id = p_id and user_id = auth.uid() and status = 'pending';
    if not found then raise exception 'Occurrence unavailable or already updated'; end if;
    insert into public.task_history(user_id, occurrence_id, action, client_operation_id)
        values(auth.uid(), p_id, p_status, gen_random_uuid());
end $$;
revoke all on function public.act_on_occurrence(uuid,text) from public, anon;
grant execute on function public.act_on_occurrence(uuid,text) to authenticated;

-- Daily totals are derived rather than client-maintained. UTC is explicit.
-- Trigger runs only on INSERT; duplicate uploads do not inflate totals.
create function public.companion_activity_total() returns trigger
language plpgsql security definer set search_path = '' as $$
begin
    insert into public.daily_activity_summaries(user_id,local_date,timezone,
        active_seconds,idle_seconds,session_count)
    values(new.user_id,(new.started_at at time zone 'UTC')::date,'UTC',
        new.active_seconds,new.idle_seconds,1)
    on conflict(user_id,local_date) do update set
        active_seconds = daily_activity_summaries.active_seconds + excluded.active_seconds,
        idle_seconds = daily_activity_summaries.idle_seconds + excluded.idle_seconds,
        session_count = daily_activity_summaries.session_count + 1, updated_at = now();
    return new;
end $$;
revoke all on function public.companion_activity_total() from public, anon, authenticated;
create trigger companion_activity_total after insert on public.activity_sessions
    for each row execute function public.companion_activity_total();
delete from public.daily_activity_summaries;
insert into public.daily_activity_summaries(user_id,local_date,timezone,active_seconds,idle_seconds,session_count)
select user_id,(started_at at time zone 'UTC')::date,'UTC',sum(active_seconds),sum(idle_seconds),count(*)
from public.activity_sessions group by user_id,(started_at at time zone 'UTC')::date;
revoke insert, update, delete on public.daily_activity_summaries from authenticated;
insert into public.companion_schema_migrations(version) values(5);
commit;
