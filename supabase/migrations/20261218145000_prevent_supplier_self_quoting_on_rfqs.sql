-- Prevent a company from submitting a supplier quote against its own RFQ.
-- Preserve verified-supplier ownership and open-RFQ requirements.
drop policy if exists quotes_insert_verified_supplier on public.rfq_quotes;

create policy quotes_insert_verified_supplier
on public.rfq_quotes
for insert
to authenticated
with check (
  exists (
    select 1
    from public.companies supplier
    where supplier.id = rfq_quotes.supplier_company_id
      and supplier.owner_id = (select auth.uid())
      and supplier.business_type in ('supplier','both')
      and supplier.verification_status = 'verified'
  )
  and exists (
    select 1
    from public.rfqs r
    where r.id = rfq_quotes.rfq_id
      and r.status = 'open'
      and r.buyer_company_id <> rfq_quotes.supplier_company_id
  )
);
