drop policy if exists listings_insert_owner on public.listings;
create policy listings_insert_owner on public.listings
for insert to authenticated
with check (
  exists (
    select 1 from public.companies c
    where c.id=listings.company_id
      and c.owner_id=(select auth.uid())
      and c.business_type in ('supplier','both')
      and c.verification_status not in ('suspended')
      and (listings.status='draft' or (listings.status='published' and c.verification_status='verified'))
  )
);

drop policy if exists listings_update_owner on public.listings;
create policy listings_update_owner on public.listings
for update to authenticated
using (
  exists (
    select 1 from public.companies c
    where c.id=listings.company_id
      and c.owner_id=(select auth.uid())
      and c.business_type in ('supplier','both')
      and c.verification_status not in ('suspended')
  )
)
with check (
  exists (
    select 1 from public.companies c
    where c.id=listings.company_id
      and c.owner_id=(select auth.uid())
      and c.business_type in ('supplier','both')
      and c.verification_status not in ('suspended')
      and (listings.status='draft' or (listings.status='published' and c.verification_status='verified'))
  )
);

drop policy if exists listing_images_upload_verified_supplier on storage.objects;
create policy listing_images_upload_verified_supplier on storage.objects
for insert to authenticated
with check (
  bucket_id='listing-images'
  and (storage.foldername(name))[2]=(select auth.uid())::text
  and exists (
    select 1 from public.companies c
    join public.listings l on l.company_id=c.id
    where c.id::text=(storage.foldername(name))[1]
      and l.id::text=(storage.foldername(name))[3]
      and c.owner_id=(select auth.uid())
      and c.business_type in ('supplier','both')
      and c.verification_status not in ('suspended')
      and l.category <> 'Produk Digital'
      and (l.status='draft' or (l.status='published' and c.verification_status='verified'))
  )
);

drop policy if exists listing_images_owner_delete on storage.objects;
create policy listing_images_owner_delete on storage.objects
for delete to authenticated
using (
  bucket_id='listing-images'
  and (storage.foldername(name))[2]=(select auth.uid())::text
  and exists (
    select 1 from public.companies c
    join public.listings l on l.company_id=c.id
    where c.id::text=(storage.foldername(name))[1]
      and l.id::text=(storage.foldername(name))[3]
      and c.owner_id=(select auth.uid())
  )
);
