alter table public.listings
  add column if not exists archived_at timestamptz;

drop policy if exists listings_update_owner on public.listings;

create policy listings_update_owner
on public.listings
for update
to authenticated
using (
  exists (
    select 1
    from public.companies c
    where c.id = listings.company_id
      and c.owner_id = (select auth.uid())
      and c.business_type = any (array['supplier'::text, 'both'::text])
      and c.verification_status <> 'suspended'::text
  )
)
with check (
  exists (
    select 1
    from public.companies c
    where c.id = listings.company_id
      and c.owner_id = (select auth.uid())
      and c.business_type = any (array['supplier'::text, 'both'::text])
      and c.verification_status <> 'suspended'::text
      and listings.status = any (array['draft'::text, 'published'::text, 'archived'::text])
      and (
        listings.status <> 'published'::text
        or c.verification_status = 'verified'::text
      )
  )
);

comment on column public.listings.archived_at is
  'Timestamp when the supplier archived the listing; archived records are retained for transaction and RFQ history.';
