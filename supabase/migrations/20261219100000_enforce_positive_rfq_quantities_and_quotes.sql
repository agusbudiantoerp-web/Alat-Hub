-- Keep RFQ and quote amounts consistent with the marketplace form validation.
-- RFQ quantity is optional, but when supplied it must be positive.
-- Supplier quotes must always contain a positive price.
alter table public.rfqs
  add constraint rfqs_quantity_positive_check
  check (quantity is null or quantity > 0);

alter table public.rfq_quotes
  drop constraint rfq_quotes_price_check,
  add constraint rfq_quotes_price_positive_check
  check (price > 0);
