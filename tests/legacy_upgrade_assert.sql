do $$ begin
    if (select count(*) from public.categories
        where user_id='c1000000-0000-0000-0000-000000000001') <> 8 then
        raise exception 'Legacy category ownership was not preserved'; end if;
    if (select active_seconds from public.daily_activity_summaries
        where user_id='c1000000-0000-0000-0000-000000000001') <> 60 then
        raise exception 'Legacy activity totals were not rebuilt'; end if;
end $$;
