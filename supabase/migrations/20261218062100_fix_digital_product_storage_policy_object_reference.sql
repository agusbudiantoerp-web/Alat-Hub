-- Qualify storage.objects.name so the correlated policy cannot bind "name" to a joined company column.
drop policy if exists digital_products_upload_supplier_submission on storage.objects;
create policy digital_products_upload_supplier_submission
on storage.objects
for insert to authenticated
with check (
  bucket_id = 'digital-products-private'
  and (storage.foldername(storage.objects.name))[2] = (select auth.uid())::text
  and exists (
    select 1
    from public.companies c
    join public.listings l on l.company_id = c.id
    where c.id::text = (storage.foldername(storage.objects.name))[1]
      and l.id::text = (storage.foldername(storage.objects.name))[3]
      and c.owner_id = (select auth.uid())
      and c.business_type in ('supplier','both')
      and c.verification_status is distinct from 'suspended'
      and l.category = 'Produk Digital'
      and l.status = 'draft'
  )
);
