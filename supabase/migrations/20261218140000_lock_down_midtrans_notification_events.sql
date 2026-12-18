-- Midtrans notification records are written and read only by trusted Edge Functions.
-- Keep RLS enabled and remove all Data API privileges from browser roles.
revoke all privileges on table public.midtrans_notification_events from anon, authenticated;
grant all privileges on table public.midtrans_notification_events to service_role;
