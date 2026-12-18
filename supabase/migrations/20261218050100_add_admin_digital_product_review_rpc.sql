create or replace function public.admin_review_digital_product(p_asset_id uuid,p_decision text,p_note text default '')
returns jsonb language plpgsql security definer set search_path = '' as $$
declare v_asset public.digital_product_assets%rowtype; v_actor uuid := auth.uid();
begin
  if v_actor is null or not public.alathub_is_admin() then raise exception 'Akses Admin diperlukan'; end if;
  if p_decision not in ('approved','rejected') then raise exception 'Keputusan tidak valid'; end if;
  select * into v_asset from public.digital_product_assets where id=p_asset_id for update;
  if not found then raise exception 'Produk digital tidak ditemukan'; end if;
  update public.digital_product_assets set review_status=p_decision,review_note=coalesce(p_note,''),reviewed_by=v_actor,reviewed_at=now(),updated_at=now() where id=p_asset_id;
  update public.listings set status=case when p_decision='approved' then 'published' else 'draft' end,updated_at=now() where id=v_asset.listing_id;
  insert into public.admin_audit_logs(actor_id,company_id,action,previous_status,new_status,reason,metadata)
  values(v_actor,v_asset.company_id,'digital_product_'||p_decision,v_asset.review_status,p_decision,coalesce(p_note,''),jsonb_build_object('digital_product_asset_id',p_asset_id,'listing_id',v_asset.listing_id));
  return jsonb_build_object('success',true,'review_status',p_decision);
end; $$;
revoke all on function public.admin_review_digital_product(uuid,text,text) from public,anon;
grant execute on function public.admin_review_digital_product(uuid,text,text) to authenticated;
