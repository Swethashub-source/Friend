-- Phase 6. Apply after 005_shared_workspace.sql.
-- Enforces active-use schedule semantics and the three-snooze response policy.
begin;

-- An active-use reminder is driven by accumulated laptop use, so a fixed clock
-- has no meaning for it. Existing active-use rows are normalized before the
-- constraint is installed because the field was already ignored by the app.
update public.reminder_templates
set scheduled_time = null
where scheduling_mode = 'active_use' and scheduled_time is not null;

alter table public.reminder_templates
    add constraint reminder_templates_active_time_null
    check (scheduling_mode <> 'active_use' or scheduled_time is null);

alter table public.reminder_occurrences
    add constraint reminder_occurrences_snooze_limit
    check (snooze_count between 0 and 3);

-- A snooze reschedules the same occurrence. The third snooze closes it as
-- skipped, which the UI labels "Not done". This function is the only write
-- path for user actions, so history and the current state stay together.
create or replace function public.act_on_occurrence(p_id uuid, p_status text) returns void
language plpgsql security invoker set search_path = '' as $$
declare
    current_status text;
    current_count integer;
    snooze_minutes integer;
    next_status text := p_status;
    next_count integer;
begin
    if p_status not in ('acknowledged','completed','missed','skipped','snoozed') then
        raise exception 'Invalid status';
    end if;

    select o.status, o.snooze_count, t.snooze_minutes
    into current_status, current_count, snooze_minutes
    from public.reminder_occurrences o
    join public.reminder_templates t
      on t.user_id = o.user_id and t.id = o.template_id
    where o.id = p_id and o.user_id = auth.uid()
    for update;

    if current_status is null then
        raise exception 'Occurrence unavailable or already updated';
    end if;
    if current_status not in ('pending','snoozed','acknowledged') then
        raise exception 'Occurrence unavailable or already updated';
    end if;

    next_count := current_count;
    if p_status = 'snoozed' then
        next_count := current_count + 1;
        if next_count >= 3 then
            next_status := 'skipped';
        else
            next_status := 'snoozed';
        end if;
    elsif p_status = 'missed' and current_status = 'acknowledged' then
        raise exception 'An acknowledged occurrence cannot be missed';
    elsif p_status = 'skipped' and current_status = 'acknowledged' then
        raise exception 'An acknowledged occurrence cannot be skipped';
    end if;

    update public.reminder_occurrences
    set status = next_status,
        snooze_count = next_count,
        due_at = case when next_status = 'snoozed'
            then now() + (snooze_minutes * interval '1 minute') else due_at end,
        acknowledged_at = case when next_status = 'acknowledged'
            then coalesce(acknowledged_at, now()) else acknowledged_at end,
        completed_at = case when next_status = 'completed' then now() else completed_at end
    where id = p_id and user_id = auth.uid();

    insert into public.task_history(user_id, occurrence_id, action, metadata, client_operation_id)
    values(
        auth.uid(), p_id, next_status,
        case when p_status = 'snoozed' and next_status = 'skipped'
            then '{"reason":"snooze_limit"}'::jsonb else '{}'::jsonb end,
        gen_random_uuid()
    );
end $$;

revoke all on function public.act_on_occurrence(uuid,text) from public, anon;
grant execute on function public.act_on_occurrence(uuid,text) to authenticated;

insert into public.companion_schema_migrations(version) values (6);
commit;
