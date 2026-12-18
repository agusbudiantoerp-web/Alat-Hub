-- Permit an owned, non-suspended supplier to submit a private digital product for moderation.
-- The listing remains draft and the asset remains pending; public reads still require approval + published listing.
drop policy if exists digital_assets_insert_verified_supplier on public.digital_product_assets;
drop policy if exists digital_assets_insert_supplier_submission on public.digital_product_assets;
create policy digital_assets_insert_supplier_submission
on public.digital_product_assets
for insert to authenticated
with check (
  review_status = 'pending'
  and exists (
    select 1
    from public.companies c
    join public.listings l on l.company_id = c.id
    where c.id = company_id
      and c.owner_id = (select auth.uid())
      and c.business_type in ('supplier','both')
      and c.verification_status <> 'suspended'
      and l.id = listing_id
      and l.category = 'Produk Digital'
      and l.status = 'draft'
  )
);

drop policy if exists digital_products_upload_verified_supplier on storage.objects;
drop policy if exists digital_products_upload_supplier_submission on storage.objects;
create policy digital_products_upload_supplier_submission
on storage.objects
for insert to authenticated
with check (
  bucket_id = 'digital-products-private'
  and (storage.foldername(name))[2] = (select auth.uid())::text
  and exists (
    select 1
    from public.companies c
    join public.listings l on l.company_id = c.id
    where c.id::text = (storage.foldername(name))[1]
      and l.id::text = (storage.foldername(name))[3]
      and c.owner_id = (select auth.uid())
      and c.business_type in ('supplier','both')
      and c.verification_status <> 'suspended'
      and l.category = 'Produk Digital'
      and l.status = 'draft'
  )
);
