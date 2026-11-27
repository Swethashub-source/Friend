-- Local upgrade fixture, run after 001-004 and before 005 in an empty disposable database.
insert into auth.users(id,email) values('c1000000-0000-0000-0000-000000000001','legacy@example.test');
set role authenticated;
select set_config('request.jwt.claims',
    '{"sub":"c1000000-0000-0000-0000-000000000001","role":"authenticated"}',false);
select public.bootstrap_companion();
insert into public.activity_sessions(id,device_id,started_at,ended_at,active_seconds,idle_seconds)
values('c2000000-0000-0000-0000-000000000001','desktop','2026-01-01T10:00Z','2026-01-01T10:01Z',60,0);
reset role;
