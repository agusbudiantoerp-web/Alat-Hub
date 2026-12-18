create table if not exists public.digital_orders (
  id uuid primary key default gen_random_uuid(),
  provider_order_id text not null unique,
  buyer_user_id uuid not null references auth.users(id),
  buyer_company_id uuid references public.companies(id),
  seller_company_id uuid not null references public.companies(id),
  listing_id uuid not null references public.listings(id),
  digital_product_asset_id uuid not null references public.digital_product_assets(id),
  amount numeric(14,2) not null check (amount > 0),
  currency text not null default 'IDR' check (currency = 'IDR'),
  payment_status text not null default 'pending'
    check (payment_status in ('pending','paid','failed','expired','cancelled','refunded','review')),
  payment_provider text not null default 'midtrans',
  midtrans_transaction_id text,
  midtrans_transaction_status text,
  midtrans_payment_type text,
  snap_token text,
  redirect_url text,
  paid_at timestamptz,
  expires_at timestamptz,
  last_payment_event_at timestamptz,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);
create index if not exists digital_orders_buyer_created_idx on public.digital_orders(buyer_user_id,created_at desc);
create index if not exists digital_orders_seller_created_idx on public.digital_orders(seller_company_id,created_at desc);
create index if not exists digital_orders_asset_idx on public.digital_orders(digital_product_asset_id);

create table if not exists public.digital_order_downloads (
  id uuid primary key default gen_random_uuid(),
  order_id uuid not null references public.digital_orders(id) on delete cascade,
  buyer_user_id uuid not null references auth.users(id),
  digital_product_asset_id uuid not null references public.digital_product_assets(id),
  downloaded_at timestamptz not null default now(),
  ip_hash text
);
create index if not exists digital_order_downloads_order_idx on public.digital_order_downloads(order_id,downloaded_at desc);

create table if not exists public.midtrans_notification_events (
  id bigint generated always as identity primary key,
  provider_order_id text not null,
  transaction_id text,
  transaction_status text not null,
  signature_valid boolean not null,
  payload jsonb not null default '{}'::jsonb,
  received_at timestamptz not null default now(),
  unique(provider_order_id,transaction_id,transaction_status)
);

alter table public.digital_orders enable row level security;
alter table public.digital_order_downloads enable row level security;
alter table public.midtrans_notification_events enable row level security;

drop policy if exists digital_orders_select_participant on public.digital_orders;
create policy digital_orders_select_participant on public.digital_orders
for select to authenticated
using (
  buyer_user_id = (select auth.uid())
  or exists (select 1 from public.companies c where c.id=seller_company_id and c.owner_id=(select auth.uid()))
  or (select public.alathub_is_admin())
);
drop policy if exists digital_downloads_select_buyer_admin on public.digital_order_downloads;
create policy digital_downloads_select_buyer_admin on public.digital_order_downloads
for select to authenticated
using (buyer_user_id=(select auth.uid()) or (select public.alathub_is_admin()));

grant select on public.digital_orders to authenticated;
grant select on public.digital_order_downloads to authenticated;
grant all on public.digital_orders to service_role;
grant all on public.digital_order_downloads to service_role;
grant all on public.midtrans_notification_events to service_role;
