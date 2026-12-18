-- Fix the listing image storage policies to inspect storage.objects.name,
-- not companies.name. Upload paths are company_id/user_id/listing_id/file.
drop policy if exists listing_images_upload_verified_supplier on storage.objects;
create policy listing_images_upload_verified_supplier
on storage.objects for insert to authenticated
with check (
  bucket_id = 'listing-images'
  and (storage.foldername(storage.objects.name))[2] = (select auth.uid())::text
  and exists (
    select 1
    from public.companies c
    join public.listings l on l.company_id = c.id
    where c.id::text = (storage.foldername(storage.objects.name))[1]
      and l.id::text = (storage.foldername(storage.objects.name))[3]
      and c.owner_id = (select auth.uid())
      and c.business_type in ('supplier', 'both')
      and c.verification_status <> 'suspended'
      and l.category <> 'Produk Digital'
      and (
        l.status = 'draft'
        or (l.status = 'published' and c.verification_status = 'verified')
      )
  )
);

drop policy if exists listing_images_owner_delete on storage.objects;
create policy listing_images_owner_delete
on storage.objects for delete to authenticated
using (
  bucket_id = 'listing-images'
  and (storage.foldername(storage.objects.name))[2] = (select auth.uid())::text
  and exists (
    select 1
    from public.companies c
    join public.listings l on l.company_id = c.id
    where c.id::text = (storage.foldername(storage.objects.name))[1]
      and l.id::text = (storage.foldername(storage.objects.name))[3]
      and c.owner_id = (select auth.uid())
      and c.business_type in ('supplier', 'both')
  )
);
