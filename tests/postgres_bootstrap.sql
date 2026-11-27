-- LOCAL DISPOSABLE PostgreSQL ONLY. Supabase already supplies these objects.
do $$ begin
    if not exists(select 1 from pg_roles where rolname='anon') then create role anon nologin; end if;
    if not exists(select 1 from pg_roles where rolname='authenticated') then
        create role authenticated nologin;
    end if;
end $$;
create schema auth;
create table auth.users (
    id uuid primary key, email text, raw_user_meta_data jsonb default '{}',
    created_at timestamptz default now(), email_confirmed_at timestamptz, last_sign_in_at timestamptz
);
create function auth.uid() returns uuid language sql stable as $$
    select (nullif(current_setting('request.jwt.claims', true), '')::jsonb->>'sub')::uuid;
$$;
grant usage on schema auth, public to authenticated, anon;
grant execute on function auth.uid() to authenticated, anon;
