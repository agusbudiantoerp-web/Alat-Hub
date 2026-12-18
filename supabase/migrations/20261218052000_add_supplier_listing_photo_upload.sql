alter table public.listings add column if not exists image_urls text[] not null default '{}';

insert into storage.buckets (id,name,public,file_size_limit,allowed_mime_types)
values ('listing-images','listing-images',true,8388608,array['image/jpeg','image/png','image/webp'])
on conflict (id) do update set public=true,file_size_limit=8388608,allowed_mime_types=excluded.allowed_mime_types;

drop policy if exists listing_images_upload_verified_supplier on storage.objects;
create policy listing_images_upload_verified_supplier on storage.objects
for insert to authenticated with check (
  bucket_id='listing-images'
  and (storage.foldername(name))[2]=(select auth.uid())::text
  and exists (
    select 1 from public.companies c
    join public.listings l on l.company_id=c.id
    where c.id::text=(storage.foldername(name))[1]
      and l.id::text=(storage.foldername(name))[3]
      and c.owner_id=(select auth.uid())
      and c.business_type in ('supplier','both')
      and c.verification_status='verified'
      and l.category <> 'Produk Digital'
  )
);
drop policy if exists listing_images_public_read on storage.objects;
create policy listing_images_public_read on storage.objects
for select to anon,authenticated using (bucket_id='listing-images');
drop policy if exists listing_images_owner_delete on storage.objects;
create policy listing_images_owner_delete on storage.objects
for delete to authenticated using (
  bucket_id='listing-images'
  and (storage.foldername(name))[2]=(select auth.uid())::text
  and exists (
    select 1 from public.companies c
    where c.id::text=(storage.foldername(name))[1]
      and c.owner_id=(select auth.uid())
  )
);
