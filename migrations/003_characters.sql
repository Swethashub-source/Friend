-- Phase 3. Apply after 002_reminders.sql.
begin;

create table public.character_profiles (
    id uuid primary key default gen_random_uuid(),
    name text not null check (length(trim(name)) between 1 and 80),
    local_image_path text,
    storage_object_path text,
    width integer check (width between 1 and 4096),
    height integer check (height between 1 and 4096),
    position_x integer not null default 30,
    position_y integer not null default 30,
    display_width integer not null default 220 check (display_width between 64 and 1024),
    display_height integer not null default 190 check (display_height between 64 and 1024),
    animation_enabled boolean not null default true,
    is_default boolean not null default false,
    created_at timestamptz not null default now(),
    updated_at timestamptz not null default now()
);
create unique index character_one_default_per_database on public.character_profiles(is_default)
    where is_default;
create index character_profiles_created on public.character_profiles(created_at desc);
create trigger character_profiles_updated_at before update on public.character_profiles
    for each row execute function public.companion_updated_at();

alter table public.character_profiles enable row level security;
revoke all on public.character_profiles from anon, authenticated;
grant select, insert, update, delete on public.character_profiles to authenticated;
-- This database is provisioned for one user. Database access is the ownership boundary.
create policy character_profiles_authenticated on public.character_profiles for all to authenticated
    using (true) with check (true);

insert into public.companion_schema_migrations(version) values (3);
commit;
