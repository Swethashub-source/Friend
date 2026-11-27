-- Phase 1. Run once in a NEW Supabase project's SQL editor as project owner.
-- This is atomic: any error rolls back the entire migration.
begin;

create table public.companion_schema_migrations (
    version integer primary key,
    applied_at timestamptz not null default now()
);
alter table public.companion_schema_migrations enable row level security;
revoke all on public.companion_schema_migrations from anon, authenticated;

create table public.profiles (
    id uuid primary key references auth.users(id) on delete cascade,
    display_name text not null default '' check (length(display_name) <= 100),
    timezone text not null default 'UTC',
    preferences jsonb not null default '{}'::jsonb
        check (jsonb_typeof(preferences) = 'object'),
    created_at timestamptz not null default now(),
    updated_at timestamptz not null default now()
);

create table public.categories (
    id uuid primary key default gen_random_uuid(),
    name text not null check (length(trim(name)) between 1 and 60),
    icon text not null default 'folder' check (length(icon) <= 40),
    colour text not null default '#6D9B8B' check (colour ~ '^#[0-9A-Fa-f]{6}$'),
    archived boolean not null default false,
    seed_key text,
    created_at timestamptz not null default now(),
    updated_at timestamptz not null default now(),
    unique (seed_key)
);
create unique index categories_name on public.categories(lower(trim(name)));
create index categories_active on public.categories(archived);

create function public.companion_updated_at() returns trigger
language plpgsql set search_path = '' as $$
begin
    new.updated_at := now();
    return new;
end;
$$;
revoke all on function public.companion_updated_at() from public, anon, authenticated;
create trigger profiles_updated_at before update on public.profiles
    for each row execute function public.companion_updated_at();
create trigger categories_updated_at before update on public.categories
    for each row execute function public.companion_updated_at();

alter table public.profiles enable row level security;
alter table public.categories enable row level security;
revoke all on public.profiles, public.categories from anon, authenticated;
grant select, insert, update, delete on public.profiles, public.categories to authenticated;
create policy profiles_owner on public.profiles for all to authenticated
    using (id = (select auth.uid())) with check (id = (select auth.uid()));
-- This database is provisioned for one user. Database access is the ownership boundary.
create policy categories_authenticated on public.categories for all to authenticated
    using (true) with check (true);

-- Invoker privileges keep RLS in force. The signed-in account bootstraps this database.
-- All seeds are in one transaction and safe to repeat after a timeout.
create function public.bootstrap_companion() returns void
language plpgsql security invoker set search_path = '' as $$
declare
    owner_id uuid := auth.uid();
begin
    if owner_id is null then
        raise exception 'Authentication required';
    end if;
    insert into public.profiles(id) values (owner_id) on conflict (id) do nothing;
    insert into public.categories(name, icon, colour, seed_key)
    select seed.name, seed.icon, seed.colour, seed.seed_key
    from (values
        ('Personal', 'person', '#7C83D4', 'personal'),
        ('Office', 'briefcase', '#4B93CB', 'office'),
        ('Study', 'book', '#B38C50', 'study'),
        ('Health', 'heart', '#5E9D89', 'health'),
        ('Fitness', 'activity', '#D4826C', 'fitness'),
        ('Projects', 'layers', '#9571B8', 'projects'),
        ('Finance', 'wallet', '#6C9770', 'finance'),
        ('Other', 'folder', '#7D8C9B', 'other')
    ) as seed(name, icon, colour, seed_key)
    on conflict do nothing;
end;
$$;
revoke all on function public.bootstrap_companion() from public, anon;
grant execute on function public.bootstrap_companion() to authenticated;

insert into public.companion_schema_migrations(version) values (1);
commit;
