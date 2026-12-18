-- RFQ state transitions are performed only by trusted database workflows.
-- Buyers can create and read their RFQs, but cannot directly rewrite RFQ status or ownership.
revoke update on table public.rfqs from authenticated;