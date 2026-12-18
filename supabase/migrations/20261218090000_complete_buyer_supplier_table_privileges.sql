-- Restore only the table privileges required by the existing ownership-based RLS policies.
-- RLS remains enabled; these grants do not bypass row-level authorization.

-- Company profile: supplier/buyer owners may create and update their own company.
revoke all on table public.companies from anon;
grant select on table public.companies to anon;
revoke delete, truncate on table public.companies from authenticated;
grant select, insert, update on table public.companies to authenticated;

-- Listings are publicly readable only through the existing published/verified RLS policy.
revoke insert, update, delete, truncate on table public.listings from anon;
grant select on table public.listings to anon;
revoke truncate on table public.listings from authenticated;
grant select, insert, update on table public.listings to authenticated;

-- Buyer RFQ creation/editing and supplier quote submission require matching SQL privileges.
revoke all on table public.rfqs from anon;
grant select on table public.rfqs to authenticated;
revoke delete, truncate on table public.rfqs from authenticated;
grant insert, update on table public.rfqs to authenticated;

revoke all on table public.rfq_quotes from anon;
grant select on table public.rfq_quotes to authenticated;
revoke delete, truncate on table public.rfq_quotes from authenticated;
grant insert, update on table public.rfq_quotes to authenticated;

-- Private operational records: client access is read-only where an RLS SELECT policy exists.
revoke all on table public.admin_audit_logs from anon, authenticated;
grant select on table public.admin_audit_logs to authenticated;

revoke all on table public.digital_orders from anon, authenticated;
grant select on table public.digital_orders to authenticated;

revoke all on table public.digital_order_downloads from anon, authenticated;
grant select on table public.digital_order_downloads to authenticated;

revoke all on table public.company_verification_documents from anon;
revoke delete, truncate on table public.company_verification_documents from authenticated;
grant select, insert, update on table public.company_verification_documents to authenticated;

-- Profile rows are provisioned/maintained by trusted server-side flows; users can read their own row.
revoke all on table public.profiles from anon, authenticated;
grant select on table public.profiles to authenticated;

-- Digital assets: suppliers submit and manage pending files; RLS prevents editing approved assets.
revoke insert, update, delete, truncate on table public.digital_product_assets from anon;
grant select on table public.digital_product_assets to anon;
grant select, insert, update, delete on table public.digital_product_assets to authenticated;
