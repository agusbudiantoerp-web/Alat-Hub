-- Atomically award one supplier quote, reject competing submitted quotes, and close the RFQ as awarded.
create or replace function public.accept_rfq_quote(p_quote_id uuid)
returns jsonb
language plpgsql
security definer
set search_path = ''
as $$
declare
  v_actor uuid := (select auth.uid());
  v_rfq_id uuid;
  v_buyer_company_id uuid;
  v_rfq_status text;
  v_quote_status text;
begin
  if v_actor is null then
    raise exception 'Authentication required' using errcode = '42501';
  end if;

  select q.rfq_id, q.status, r.buyer_company_id, r.status
    into v_rfq_id, v_quote_status, v_buyer_company_id, v_rfq_status
  from public.rfq_quotes q
  join public.rfqs r on r.id = q.rfq_id
  where q.id = p_quote_id
  for update of r, q;

  if not found then
    raise exception 'Quote or RFQ not found' using errcode = 'P0002';
  end if;

  if not exists (
    select 1 from public.companies c
    where c.id = v_buyer_company_id and c.owner_id = v_actor
      and c.business_type in ('buyer', 'both')
  ) then
    raise exception 'Only the RFQ owner can award a quote' using errcode = '42501';
  end if;

  if v_rfq_status <> 'open' or v_quote_status <> 'submitted' then
    raise exception 'RFQ must be open and quote must be submitted' using errcode = '22023';
  end if;

  update public.rfq_quotes
     set status = case when id = p_quote_id then 'accepted' else 'rejected' end
   where rfq_id = v_rfq_id and status = 'submitted';

  update public.rfqs
     set status = 'awarded', updated_at = now()
   where id = v_rfq_id;

  return jsonb_build_object(
    'success', true,
    'rfq_id', v_rfq_id,
    'accepted_quote_id', p_quote_id,
    'rfq_status', 'awarded'
  );
end;
$$;

revoke all on function public.accept_rfq_quote(uuid) from public;
revoke all on function public.accept_rfq_quote(uuid) from anon;
grant execute on function public.accept_rfq_quote(uuid) to authenticated;