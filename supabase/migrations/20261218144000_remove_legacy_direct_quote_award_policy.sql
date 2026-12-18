-- RFQ quote acceptance is performed only through the atomic accept_rfq_quote RPC.
-- Remove the legacy RLS UPDATE policy so no future table grant can reopen direct awards.
drop policy if exists quotes_update_buyer_award on public.rfq_quotes;
