-- Keep supplier verification uploads scoped to the company and its owner.
-- The explicit storage.objects.name reference avoids accidentally resolving
-- the company table's "name" column inside the correlated EXISTS clause.

drop policy if exists alathub_verification_docs_upload on storage.objects;

create policy alathub_verification_docs_upload
on storage.objects
for insert
to authenticated
with check (
  bucket_id = 'company-verification-documents'
  and (storage.foldername(name))[2] = (select auth.uid())::text
  and exists (
    select 1
    from public.companies c
    where c.id::text = (storage.foldername(storage.objects.name))[1]
      and c.owner_id = (select auth.uid())
      and c.business_type in ('supplier', 'both')
  )
);
