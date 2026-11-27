-- Run only in Supabase SQL Editor as administrator. Never ship an admin key.
select u.id as user_id, u.email, p.display_name,
       u.created_at as signed_up_at, u.email_confirmed_at, u.last_sign_in_at,
       d.device_label, d.registered_at, d.last_seen_at
from auth.users u
left join public.profiles p on p.id=u.id
left join public.device_registrations d on d.user_id=u.id
order by u.created_at desc;

-- Device replacement procedure (manual administrator action):
-- 1. User signs out on old laptop. Revoke old Auth sessions via your trusted admin workflow.
-- 2. Run the statement below with the intended UUID, then sign in on the new laptop.
-- delete from public.device_registrations where user_id = 'USER_UUID';
