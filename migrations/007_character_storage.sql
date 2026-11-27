-- Apply after 006. Supabase supplies the storage schema and Storage API.
begin;

insert into storage.buckets (id, name, public, file_size_limit, allowed_mime_types)
values ('companion-characters', 'companion-characters', false, 8388608,
    array['image/png', 'image/jpeg', 'image/webp']);

create policy character_images_owner_read on storage.objects
    for select to authenticated
    using (bucket_id = 'companion-characters'
        and (storage.foldername(name))[1] = (select auth.uid()::text));
create policy character_images_owner_insert on storage.objects
    for insert to authenticated
    with check (bucket_id = 'companion-characters'
        and (storage.foldername(name))[1] = (select auth.uid()::text));

-- Images are immutable through the client. Replacement creates a new object.
-- Keep historical local-only profiles valid until their user saves an image again.
alter table public.character_profiles add constraint character_storage_owner_path
    check (storage_object_path is null
        or split_part(storage_object_path, '/', 1) = user_id::text);

insert into public.companion_schema_migrations(version) values (7);
commit;
