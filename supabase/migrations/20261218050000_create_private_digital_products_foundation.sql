create table if not exists public.digital_product_assets (
  id uuid primary key default gen_random_uuid(),
  listing_id uuid not null unique references public.listings(id) on delete cascade,
  company_id uuid not null references public.companies(id) on delete cascade,
  storage_path text not null unique,
  original_filename text not null,
  mime_type text not null,
  file_format text not null check (file_format in ('xlsx','xls','csv','html','zip','pdf','docx','pptx')),
  file_size_bytes bigint not null check (file_size_bytes > 0 and file_size_bytes <= 20971520),
  short_contents text not null default '',
  review_status text not null default 'pending' check (review_status in ('pending','approved','rejected')),
  review_note text not null default '',
  reviewed_by uuid references auth.users(id),
  reviewed_at timestamptz,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);
create index if not exists digital_product_assets_company_created_idx on public.digital_product_assets(company_id, created_at desc);
create index if not exists digital_product_assets_review_status_idx on public.digital_product_assets(review_status, created_at desc);
alter table public.digital_product_assets enable row level security;
drop policy if exists digital_assets_select_public_approved on public.digital_product_assets;
create policy digital_assets_select_public_approved on public.digital_product_assets for select to anon, authenticated using (review_status = 'approved' and exists (select 1 from public.listings l where l.id = listing_id and l.status = 'published'));
drop policy if exists digital_assets_select_owner_admin on public.digital_product_assets;
create policy digital_assets_select_owner_admin on public.digital_product_assets for select to authenticated using (exists (select 1 from public.companies c where c.id = company_id and c.owner_id = (select auth.uid())) or (select public.alathub_is_admin()));
drop policy if exists digital_assets_insert_verified_supplier on public.digital_product_assets;
create policy digital_assets_insert_verified_supplier on public.digital_product_assets for insert to authenticated with check (
  review_status = 'pending' and exists (
    select 1 from public.companies c join public.listings l on l.company_id = c.id
    where c.id = company_id and c.owner_id = (select auth.uid())
      and c.business_type in ('supplier','both') and c.verification_status = 'verified'
      and l.id = listing_id and l.category = 'Produk Digital' and l.status = 'draft'
  )
);
drop policy if exists digital_assets_update_owner_admin on public.digital_product_assets;
create policy digital_assets_update_owner_admin on public.digital_product_assets for update to authenticated using (
  (exists (select 1 from public.companies c where c.id = company_id and c.owner_id = (select auth.uid())) and review_status <> 'approved')
  or (select public.alathub_is_admin())
) with check (
  (exists (select 1 from public.companies c where c.id = company_id and c.owner_id = (select auth.uid())) and review_status = 'pending')
  or (select public.alathub_is_admin())
);
drop policy if exists digital_assets_delete_owner_admin on public.digital_product_assets;
create policy digital_assets_delete_owner_admin on public.digital_product_assets for delete to authenticated using (
  (exists (select 1 from public.companies c where c.id = company_id and c.owner_id = (select auth.uid())) and review_status <> 'approved')
  or (select public.alathub_is_admin())
);
insert into storage.buckets (id, name, public, file_size_limit, allowed_mime_types)
values ('digital-products-private','digital-products-private',false,20971520,array[
'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet','application/vnd.ms-excel','text/csv','text/html','application/zip','application/pdf','application/vnd.openxmlformats-officedocument.wordprocessingml.document','application/vnd.openxmlformats-officedocument.presentationml.presentation'
]) on conflict (id) do update set public=false,file_size_limit=20971520,allowed_mime_types=excluded.allowed_mime_types;
drop policy if exists digital_products_upload_verified_supplier on storage.objects;
create policy digital_products_upload_verified_supplier on storage.objects for insert to authenticated with check (
  bucket_id='digital-products-private' and (storage.foldername(name))[2]=(select auth.uid())::text
  and exists (
    select 1 from public.companies c join public.listings l on l.company_id=c.id
    where c.id::text=(storage.foldername(name))[1] and l.id::text=(storage.foldername(name))[3]
      and c.owner_id=(select auth.uid()) and c.business_type in ('supplier','both')
      and c.verification_status='verified' and l.category='Produk Digital' and l.status='draft'
  )
);
drop policy if exists digital_products_read_owner_admin on storage.objects;
create policy digital_products_read_owner_admin on storage.objects for select to authenticated using (
  bucket_id='digital-products-private' and ((storage.foldername(name))[2]=(select auth.uid())::text or (select public.alathub_is_admin()))
);
drop policy if exists digital_products_delete_owner_admin on storage.objects;
create policy digital_products_delete_owner_admin on storage.objects for delete to authenticated using (
  bucket_id='digital-products-private' and ((storage.foldername(name))[2]=(select auth.uid())::text or (select public.alathub_is_admin()))
);
