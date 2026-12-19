-- Include Buyer and Supplier companies in the Admin verification workflow.
-- Preserve owner-scoped document uploads and Admin-only status decisions.

create or replace function public.admin_set_company_verification_status(
  p_company_id uuid,
  p_status text,
  p_reason text default ''
)
returns jsonb
language plpgsql
security definer
set search_path = ''
as $function$
declare
  v_old_status text;
  v_name text;
  v_business_type text;
  v_action text;
begin
  if (select auth.uid()) is null or not (select public.alathub_is_admin()) then
    raise exception 'Admin access required' using errcode = '42501';
  end if;
  if p_status not in ('verified','rejected','suspended','pending') then
    raise exception 'Invalid verification status' using errcode = '22023';
  end if;
  if p_status in ('rejected','suspended') and length(trim(coalesce(p_reason,''))) < 5 then
    raise exception 'Alasan penolakan atau penangguhan minimal 5 karakter' using errcode = '22023';
  end if;

  select c.verification_status, c.name, c.business_type
    into v_old_status, v_name, v_business_type
  from public.companies c
  where c.id = p_company_id
    and c.business_type in ('buyer','supplier','both')
  for update;
  if not found then
    raise exception 'Company not found' using errcode = 'P0002';
  end if;

  update public.companies
  set verification_status = p_status, updated_at = now()
  where id = p_company_id;

  v_action := case
    when v_business_type = 'buyer' then 'buyer_verification_status_changed'
    else 'supplier_verification_status_changed'
  end;

  insert into public.admin_audit_logs(actor_id, company_id, action, previous_status, new_status, reason, metadata)
  values (
    (select auth.uid()), p_company_id, v_action,
    v_old_status, p_status, coalesce(trim(p_reason),''),
    jsonb_build_object('company_name',v_name,'business_type',v_business_type)
  );

  return jsonb_build_object(
    'company_id',p_company_id,
    'company_name',v_name,
    'business_type',v_business_type,
    'previous_status',v_old_status,
    'new_status',p_status
  );
end;
$function$;

drop policy if exists verification_documents_owner_insert on public.company_verification_documents;
create policy verification_documents_owner_insert
on public.company_verification_documents
for insert
to authenticated
with check (
  uploaded_by = (select auth.uid())
  and review_status = 'pending'
  and reviewed_by is null
  and exists (
    select 1
    from public.companies c
    where c.id = company_verification_documents.company_id
      and c.owner_id = (select auth.uid())
      and c.business_type in ('buyer','supplier','both')
  )
);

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
    where c.id::text = (storage.foldername(objects.name))[1]
      and c.owner_id = (select auth.uid())
      and c.business_type in ('buyer','supplier','both')
  )
);
