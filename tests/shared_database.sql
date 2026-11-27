-- Run against a DISPOSABLE migrated project as SQL Editor administrator.
-- Everything is rolled back. Failure aborts the transaction.
begin;
insert into auth.users(id, email, raw_user_meta_data) values
('a1000000-0000-0000-0000-000000000001','friend-test-a@example.test','{"display_name":"Test A"}'),
('b1000000-0000-0000-0000-000000000002','friend-test-b@example.test','{"display_name":"Test B"}');

set local role authenticated;
select set_config('request.jwt.claims',
    '{"sub":"a1000000-0000-0000-0000-000000000001","role":"authenticated"}',true);
select public.bootstrap_companion();
select public.register_companion_device('a2000000-0000-0000-0000-000000000001','Test laptop A');
select public.register_companion_device('a2000000-0000-0000-0000-000000000001','Test laptop A');
insert into public.categories(id,name) values('a3000000-0000-0000-0000-000000000001','Private A');
insert into public.reminder_templates(id,category_id,title,message,scheduling_mode,scheduled_time)
values('a5000000-0000-0000-0000-000000000001','a3000000-0000-0000-0000-000000000001',
       'Owned reminder','Test','fixed_time','10:00');
insert into public.reminder_occurrences(id,template_id,occurrence_key,scheduled_for,due_at)
values('a6000000-0000-0000-0000-000000000001','a5000000-0000-0000-0000-000000000001',
       'test-occurrence','2026-01-01T10:00Z','2026-01-01T10:00Z');
select public.act_on_occurrence('a6000000-0000-0000-0000-000000000001','completed');
insert into public.reminder_templates(
    id,category_id,title,message,scheduling_mode,interval_minutes,scheduled_time
)
values(
    'a5000000-0000-0000-0000-000000000002',
    'a3000000-0000-0000-0000-000000000001',
    'Active reminder','Test active use','active_use',30,null
);
insert into public.reminder_occurrences(id,template_id,occurrence_key,scheduled_for,due_at)
values(
    'a6000000-0000-0000-0000-000000000002',
    'a5000000-0000-0000-0000-000000000002',
    'active-test-occurrence','2026-01-01T11:00Z','2026-01-01T11:00Z'
);
select public.act_on_occurrence('a6000000-0000-0000-0000-000000000002','snoozed');
select public.act_on_occurrence('a6000000-0000-0000-0000-000000000002','snoozed');
select public.act_on_occurrence('a6000000-0000-0000-0000-000000000002','snoozed');
insert into public.activity_sessions(id,device_id,started_at,ended_at,active_seconds,idle_seconds)
values('a4000000-0000-0000-0000-000000000001','a2000000-0000-0000-0000-000000000001','2026-01-01T10:00Z','2026-01-01T10:01Z',60,0);
insert into public.activity_sessions(id,device_id,started_at,ended_at,active_seconds,idle_seconds)
values('a4000000-0000-0000-0000-000000000001','a2000000-0000-0000-0000-000000000001','2026-01-01T10:00Z','2026-01-01T10:01Z',60,0)
on conflict(id) do nothing;
do $$ begin
    if (select count(*) from public.task_history) <> 4 then raise exception 'Missing action history'; end if;
    if (select status from public.reminder_occurrences
        where id='a6000000-0000-0000-0000-000000000002') <> 'skipped'
        or (select snooze_count from public.reminder_occurrences
        where id='a6000000-0000-0000-0000-000000000002') <> 3
    then raise exception 'Three-snooze policy failed'; end if;
    begin
        perform public.act_on_occurrence('a6000000-0000-0000-0000-000000000001','completed');
        raise exception 'Duplicate completion accepted';
    exception when raise_exception then
        if sqlerrm = 'Duplicate completion accepted' then raise; end if;
    end;
    begin
        insert into public.activity_sessions(id,device_id,started_at,ended_at)
        values(gen_random_uuid(),'unregistered','2026-01-01T10:00Z','2026-01-01T10:01Z');
        raise exception 'Unregistered activity accepted';
    exception when insufficient_privilege then null;
    end;
    if (select count(*) from public.profiles) <> 1 then raise exception 'Profile isolation failed'; end if;
    if (select active_seconds from public.daily_activity_summaries where local_date='2026-01-01') <> 60
        then raise exception 'Duplicate upload inflated totals'; end if;
    begin
        perform public.register_companion_device('a2000000-0000-0000-0000-000000000003','Other laptop');
        raise exception 'Second installation accepted';
    exception when raise_exception then
        if sqlerrm = 'Second installation accepted' then raise; end if;
    end;
end $$;

select set_config('request.jwt.claims',
    '{"sub":"b1000000-0000-0000-0000-000000000002","role":"authenticated"}',true);
select public.bootstrap_companion();
do $$ begin
    if exists(select 1 from public.categories where name='Private A') then
        raise exception 'Cross-user read allowed'; end if;
    if exists(select 1 from public.activity_sessions) then raise exception 'Activity leaked'; end if;
    begin
        insert into public.categories(user_id,name)
        values('a1000000-0000-0000-0000-000000000001','Forged owner');
        raise exception 'Forged owner accepted';
    exception when insufficient_privilege then null;
    end;
    begin
        insert into public.reminder_templates(category_id,title,message,scheduling_mode,scheduled_time)
        values('a3000000-0000-0000-0000-000000000001','Bad parent','test','fixed_time','10:00');
        raise exception 'Cross-user parent accepted';
    exception when foreign_key_violation then null;
    end;
    update public.categories set name='Stolen' where id='a3000000-0000-0000-0000-000000000001';
    if found then raise exception 'Cross-user update allowed'; end if;
end $$;
reset role;
set local role anon;
do $$ begin
    begin
        perform * from public.categories;
        raise exception 'Anonymous read allowed';
    exception when insufficient_privilege then null;
    end;
end $$;
reset role;
delete from auth.users where id='a1000000-0000-0000-0000-000000000001';
do $$ begin
    if exists(select 1 from public.reminder_templates
        where user_id='a1000000-0000-0000-0000-000000000001') then
        raise exception 'Account deletion did not cascade'; end if;
end $$;
rollback;
