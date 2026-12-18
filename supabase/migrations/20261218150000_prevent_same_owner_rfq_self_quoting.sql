-- Prevent a user from bidding on an RFQ owned by any company they control,
-- including when the buyer and supplier use different company records.
drop policy if exists quotes_insert_verified_supplier on public.rfq_quotes;

create policy quotes_insert_verified_supplier
on public.rfq_quotes
for insert
to authenticated
with check (
  exists (
    select 1
    from public.companies supplier
    join public.rfqs r on r.id = rfq_quotes.rfq_id
    join public.companies buyer on buyer.id = r.buyer_company_id
    where supplier.id = rfq_quotes.supplier_company_id
      and supplier.owner_id = (select auth.uid())
      and supplier.business_type in ('supplier', 'both')
      and supplier.verification_status = 'verified'
      and r.status = 'open'
      and buyer.owner_id <> supplier.owner_id
  )
);
