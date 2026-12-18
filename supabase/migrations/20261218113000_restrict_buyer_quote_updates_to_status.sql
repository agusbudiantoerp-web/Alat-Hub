-- Buyers may award a supplier quote by changing status only.
-- Prevent buyer sessions from rewriting price, supplier, RFQ linkage, or quote content.
revoke update on table public.rfq_quotes from authenticated;
grant update (status) on table public.rfq_quotes to authenticated;
