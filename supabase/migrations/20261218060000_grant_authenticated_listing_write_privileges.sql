-- Allow signed-in users to reach the listings INSERT/UPDATE RLS policies.
-- Ownership, supplier role, suspension and publish-state checks remain enforced by RLS.
grant insert, update on table public.listings to authenticated;
