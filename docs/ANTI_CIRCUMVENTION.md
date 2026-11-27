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

- `services/contact_guard.py` applies a shared 10,000-character maximum to every free-text value passed through its validation helper, before contact-pattern scanning, and detects common email, phone, URL, social-handle, and
  simple obfuscated-contact patterns in plain text. URL checks include HTTP(S), FTP, `www.` and common `hxxp(s)://` disguises, including whitespace around URL separators. Before scanning it normalizes Unicode
  compatibility forms, removes zero-width formatting characters, recognizes common
  bracketed `[at]` / `[dot]` email separators, and flags spaced obfuscations such as
  `procurement at example dot co dot id`, `wa dot me`, and `t dot me`. Regression
  tests also cover full-width email separators. This raises the cost of casual evasion but
  does not defeat deliberate encoding, spacing, screenshots, or human-assisted exchange.
  Current server-side checks cover
  company registration fields, listing text fields, RFQ text fields, quotation notes
  and lead time, order status notes, and RFQ messages. This remains heuristic defense
  in depth, not a guarantee against circumvention.
- Store scan outcome, category, actor, object type, and timestamp in an audit/moderation
  event. Do not store the rejected raw contact string in ordinary logs.
- Notification titles/bodies are screened centrally before persistence; unsafe payloads
  are replaced with a generic in-platform message, and notification destinations must
  be local application paths. Administrator moderation reasons use the same text guard.
- Apply rate limits and moderation escalation to repeated attempts.
- Validate administrator free-text rejection/suspension reasons with the same contact guard before storing them in audit history; privileged roles must not become an unfiltered path for contact details or external links.
- Order PDF/JPG/PNG uploads are signature-checked and scanned with ClamAV INSTREAM before private storage. Scanner outage or invalid response fails closed; malware rejections create an audit event without storing the file. Production startup requires a configured ClamAV host.
- OCR, QR extraction, image-based contact detection, and document content moderation are not implemented; text scanning does not inspect embedded images or contact details inside attachments.
- Block or review external links in listing descriptions and uploaded documents.
- Screen carrier names, internal delivery references, and buyer goods-receipt notes with the same server-side contact filter; keep tracking references internal to authenticated order participants.
- Apply the same contact screening to warranty-claim descriptions and supplier/buyer resolution notes; warranty discussions remain attached to the authenticated order rather than exchanging direct contact details.
- Keep company verification, listing approval, supplier invitation, RFQ visibility,
  and quotation/order authorization enforced server-side. Buyer supplier invitations are
  unique per RFQ/company, limited to verified category- and province-matched suppliers,
  audited, and delivered only through internal notifications. Suppliers can decline an
  unanswered invitation; buyers can withdraw an unanswered invitation; closing an RFQ
  expires unanswered invitations. Each lifecycle transition is authorized and audited.
- Do not reveal buyer/supplier contact details merely because a user is logged in.
- Use unique in-platform order IDs, status history, downloadable platform documents,
  and dispute handling so the platform remains useful after quotation acceptance.

## Aturan komunikasi setelah RFQ dimenangkan

- Selama RFQ masih terbuka, buyer hanya dapat memulai percakapan dengan supplier
  yang telah mengirim quotation atau supplier yang telah memulai thread RFQ.
- Setelah buyer menerima satu quotation dan order terbentuk, daftar penerima pesan
  RFQ dibatasi hanya pada supplier pemenang yang tercatat pada order tersebut.
- Supplier yang tidak memenangkan RFQ tidak lagi dapat membuka kanal percakapan RFQ
  setelah status berubah menjadi awarded; buyer juga tidak dapat mengirim pesan baru
  kepada supplier yang kalah melalui endpoint RFQ.
- Percakapan order tetap tersedia bagi buyer dan supplier pemenang melalui kanal order.
  Aturan ini menjaga diskusi komersial dan bukti komunikasi tetap berada di AlatHub.

Regression test memeriksa bahwa pesan kepada supplier yang kalah ditolak setelah award,
sedangkan pesan kepada supplier pemenang tetap dapat disimpan. Kontrol ini mengurangi
jalur komunikasi pasca-award di luar platform, tetapi tidak mencegah para pihak bertukar
kontak melalui kanal lain di luar kendali AlatHub.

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
complete anti-circumvention system. Before production release, configure and verify a reachable ClamAV service, add OCR/QR and image-based contact detection, expand adversarial bypass coverage, independently verify all write routes, and implement audited contact disclosure only for accepted orders. No contact-disclosure workflow is enabled in the
current MVP. Do not claim that text filtering alone prevents off-platform transactions.


### Penyaringan handle tanpa menghambat percakapan normal
Pola handle sosial mensyaratkan penanda yang eksplisit seperti `@handle`, `:`, atau `.` setelah nama layanan. Penyebutan biasa seperti “WA untuk konfirmasi jadwal” tidak otomatis dianggap sebagai pembagian kontak. Pemeriksaan nomor telepon, email, URL, dan domain eksternal berjalan terpisah. Perubahan pola wajib disertai test positif untuk kontak dan test negatif untuk kalimat operasional normal.


### Nama file dan metadata unggahan

Nama file asli dan keterangan dokumen ikut melewati contact guard sebelum disimpan. Ini mencegah nomor telepon, alamat email, akun sosial, atau domain eksternal disisipkan melalui nama file yang tampil pada ruang kerja order. Pemeriksaan ini berbasis teks; gambar hasil scan dan konten visual di dalam PDF/JPG/PNG belum menjalani OCR/QR moderation dan tetap memerlukan kontrol operasional.
