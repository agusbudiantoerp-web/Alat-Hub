-- Record buyer RFQ and supplier quote activity for Admin review.
-- The trigger function is not callable by clients; it writes to the Admin-only audit table.

create or replace function public.audit_rfq_and_quote_activity()
returns trigger
language plpgsql
security definer
set search_path = ''
as $function$
declare
  v_actor uuid;
  v_company uuid;
  v_action text;
  v_previous text;
  v_next text;
  v_reason text;
  v_metadata jsonb := '{}'::jsonb;
  v_rfq_title text;
begin
  if tg_table_name = 'rfqs' then
    v_company := new.buyer_company_id;
    v_rfq_title := new.title;
    if tg_op = 'INSERT' then
      v_action := 'rfq_created';
      v_next := new.status;
      v_reason := 'Buyer membuat permintaan penawaran';
      v_metadata := jsonb_build_object(
        'rfq_id', new.id,
        'title', new.title,
        'category', new.category,
        'quantity', new.quantity,
        'unit', new.unit,
        'delivery_city', new.delivery_city,
        'delivery_province', new.delivery_province
      );
    elsif new.status is distinct from old.status then
      v_action := 'rfq_status_changed';
      v_previous := old.status;
      v_next := new.status;
      v_reason := 'Status RFQ berubah';
      v_metadata := jsonb_build_object(
        'rfq_id', new.id,
        'title', new.title,
        'category', new.category
      );
    else
      return new;
    end if;
  elsif tg_table_name = 'rfq_quotes' then
    v_company := new.supplier_company_id;
    select r.title into v_rfq_title from public.rfqs r where r.id = new.rfq_id;
    if tg_op = 'INSERT' then
      v_action := 'rfq_quote_submitted';
      v_next := new.status;
      v_reason := 'Supplier mengirim penawaran';
      v_metadata := jsonb_build_object(
        'rfq_id', new.rfq_id,
        'quote_id', new.id,
        'rfq_title', v_rfq_title,
        'price', new.price,
        'lead_time_days', new.lead_time_days
      );
    elsif new.status is distinct from old.status then
      v_action := case when new.status = 'accepted'
        then 'rfq_quote_accepted'
        else 'rfq_quote_status_changed'
      end;
      v_previous := old.status;
      v_next := new.status;
      v_reason := case when new.status = 'accepted'
        then 'Buyer menerima penawaran supplier'
        else 'Status penawaran berubah'
      end;
      v_metadata := jsonb_build_object(
        'rfq_id', new.rfq_id,
        'quote_id', new.id,
        'rfq_title', v_rfq_title,
        'price', new.price,
        'lead_time_days', new.lead_time_days
      );
    else
      return new;
    end if;
  else
    return new;
  end if;

  v_actor := (select auth.uid());
  if v_actor is null then
    select c.owner_id into v_actor
    from public.companies c
    where c.id = v_company;
  end if;

  if v_actor is not null then
    insert into public.admin_audit_logs(
      actor_id, company_id, action, previous_status, new_status, reason, metadata
    ) values (
      v_actor, v_company, v_action, v_previous, v_next, v_reason, v_metadata
    );
  end if;

  return new;
end;
$function$;

revoke all on function public.audit_rfq_and_quote_activity() from public, anon, authenticated;

drop trigger if exists audit_rfqs_activity on public.rfqs;
create trigger audit_rfqs_activity
after insert or update of status on public.rfqs
for each row execute function public.audit_rfq_and_quote_activity();

drop trigger if exists audit_rfq_quotes_activity on public.rfq_quotes;
create trigger audit_rfq_quotes_activity
after insert or update of status on public.rfq_quotes
for each row execute function public.audit_rfq_and_quote_activity();
