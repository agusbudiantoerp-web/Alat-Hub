-- All buyer quote awards must pass through accept_rfq_quote(uuid).
-- The browser currently inserts supplier quotes but does not edit quote rows directly.
-- Remove both table-level and column-level UPDATE grants from authenticated clients.
revoke update on table public.rfq_quotes from authenticated;
revoke update (status) on table public.rfq_quotes from authenticated;
