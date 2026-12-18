drop policy if exists listings_select_admin on public.listings;
create policy listings_select_admin
on public.listings for select to authenticated
using ((select public.alathub_is_admin()));