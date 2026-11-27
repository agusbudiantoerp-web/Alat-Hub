# AlatHub — Anti-circumvention controls

## Objective

Keep sourcing, supplier discovery, RFQs, quotations, revisions, acceptance, and order
records inside AlatHub. Reduce leakage of buyer/supplier contact details before a
commercial decision is recorded. No text filter can guarantee that users will never
move a transaction off-platform.

## Product rules

1. Public listing pages must show business capabilities and service areas, not personal
   phone numbers, personal email addresses, messaging handles, or external contact links.
2. RFQs are visible only to invited or eligible suppliers. Do not expose buyer contact
   details in supplier RFQ feeds.
3. Supplier quotations and buyer questions must be exchanged through platform records.
4. Reveal only the minimum company/contact information required for an accepted order
   and the operational handover. Record the disclosure event and actor.
5. Never put phone numbers, email addresses, messaging handles, or private documents in
   public URLs, page metadata, analytics events, or notification previews.
6. Prohibit contact-detail exchange and external payment instructions in listing, RFQ,
   quotation, review, and pre-award message text under the platform terms.
7. Provide a clear in-platform dispute and support path; do not make contact blocking
   the only way to solve a buyer/supplier problem.

## Technical controls (layered)

- app/services/contact_guard.py detects common email, phone, URL, social-handle, and
  simple obfuscated-contact patterns in plain text. It is a defense-in-depth helper;
  routes must call it server-side before saving user-generated content.
- Store scan outcome, category, actor, object type, and timestamp in an audit/moderation
  event. Do not store the rejected raw contact string in ordinary logs.
- Apply rate limits and moderation escalation to repeated attempts.
- Validate and scan uploaded documents/images separately; OCR and image moderation
  are required before any claim that attachments are covered.
- Block or review external links in listing descriptions and uploaded documents.
- Keep company verification, listing approval, supplier invitation, RFQ visibility,
  and quotation/order authorization enforced server-side.
- Do not reveal buyer/supplier contact details merely because a user is logged in.
- Use unique in-platform order IDs, status history, downloadable platform documents,
  and dispute handling so the platform remains useful after quotation acceptance.

## Commercial levers

- Supplier subscriptions should provide measurable platform value (qualified RFQs,
  response tools, analytics, verified profile), not simply hide contact information.
- Consider commission or success fees only with transparent terms and a workable
  order-confirmation process.
- Use buyer/supplier incentives, service guarantees, moderation, and reliable support.
  Do not rely on punitive blocking alone.

## Known limitations / release gate

The detector is heuristic and may produce false positives or miss obfuscated, encoded,
image-based, audio, or newly invented contact formats. It must not be treated as a
complete anti-circumvention system. Before release, integrate it into every relevant
write route, add attachment scanning, test bypass attempts, and verify that contact
disclosure follows accepted-order permissions. Until those controls are implemented
and tested, do not claim this control is active across the entire application.
