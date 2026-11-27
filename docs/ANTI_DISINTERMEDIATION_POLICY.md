# AlatHub — Anti-disintermediation and transaction retention policy

## Product objective

AlatHub must minimize buyer and supplier transactions that originate on the platform but move off-platform to avoid platform fees, records, or services. The objective is not to prevent legitimate site visits, inspections, technical clarification, or lawful direct meetings. The objective is to keep the commercial workflow, decision trail, purchase commitment, payment evidence, delivery/receipt, warranty, and dispute record inside AlatHub.

No control can guarantee zero off-platform transactions. The product must combine proportionate prevention, detection, and strong reasons to complete transactions on-platform.

## Mandatory rules for every feature

1. Never publish personal phone numbers, personal email addresses, WhatsApp/Telegram IDs, or direct-contact links on public listing pages or public RFQ pages.
2. Do not automatically disclose buyer/supplier phone numbers when a quotation is accepted or an order is created. Personal contact details remain masked by default.
3. Provide an in-platform communication channel scoped to the RFQ/order. Messages, attachments, quotation revisions, decisions, and commercial clarifications should remain linked to that transaction.
4. Detect likely contact-exchange attempts in user-generated text and attachments where technically and legally appropriate. Detection must cover common obfuscations and local formats, but must not be described as perfect. Do not silently discard legitimate technical content; explain blocked content and provide a safe in-platform alternative.
5. Allow physical inspection, site visits, equipment demonstrations, and safety/technical coordination. Record the appointment and its purpose in the transaction timeline. Do not make a physical meeting itself a policy violation.
6. Keep RFQ, quotation comparison, revisions, accepted commercial snapshot, PO, invoice, payment status/evidence, delivery documents, goods receipt, warranty, and dispute resolution in AlatHub.
7. Do not permit a quote or PO decision to be replaced by an undocumented chat or verbal agreement. Material commercial changes must create a new revision and explicit buyer/supplier acceptance.
8. Keep contact access, message moderation, document access, and transaction actions role-scoped and audit logged. Avoid exposing sensitive personal or commercial information to unrelated users.
9. Apply anti-bypass rules transparently and proportionately. Do not blanket-ban pre-existing relationships or punish legitimate operational coordination without evidence.
10. Provide a clear transaction declaration and a report path when users indicate a transaction was moved off-platform. Use evidence and human review before sanctions.

## Retention mechanisms — why users should stay

- Verified business accounts and documented supplier credentials (clearly labelled as internal review unless an authoritative verification source is connected).
- Comparable, structured quotations and revision history.
- Digital PO and contract/document history.
- Payment provider integration and payment status/evidence, without AlatHub informally holding customer funds.
- Delivery/mobilization milestones, proof of delivery, and buyer goods receipt.
- Warranty claims, return handling, and dispute resolution.
- Supplier performance history, repeat-order convenience, saved procurement specifications, and company approval workflows.
- Buyer-side procurement controls and supplier-side invoice/order management.

The platform must not rely only on transaction commission. Subscription, qualified lead services, supplier tools, promoted listings with disclosure, and optional transaction services can reduce the incentive to bypass. Any fee must be transparent before the user commits.

## Current code change in this branch

- Buyer and supplier personal phone numbers are no longer rendered in the dashboard quotation and order tables.
- Dashboard copy directs parties to keep transaction coordination in AlatHub.
- Security documentation now records that phone numbers are not automatically disclosed after quotation acceptance.

This is a UI-level privacy control only. It does not yet remove phone data from the database, implement masked calling/SMS, detect contact details in every text or file, or provide a complete in-platform chat. It must not be represented as complete anti-bypass protection.

## Required implementation backlog

### P0 — before public launch
- [ ] Add RFQ/order-scoped buyer-supplier messaging with access checks and audit trail.
- [ ] Add contact-detail detection and safe moderation for listing text, RFQ fields, quote notes, messages, and uploaded documents.
- [ ] Prevent raw contact disclosure through every route, API response, export, notification, template, and file metadata.
- [ ] Add physical inspection/site-visit scheduling and transaction timeline events.
- [ ] Add a transaction commitment declaration and off-platform bypass report workflow.
- [ ] Add end-to-end tests proving unrelated users cannot access messages or contact data.
- [ ] Add security review for data retention, privacy notice, moderation appeals, and evidence handling.

### P1 — transaction completion
- [ ] Digital PO, contract acceptance, and immutable commercial revision snapshots.
- [ ] Payment partner integration with provider-hosted payment flow; AlatHub must not custody funds without the required licensing and legal structure.
- [ ] Delivery milestones, proof of delivery, and goods receipt.
- [ ] Invoice reconciliation, warranty, returns, and dispute workflows.
- [ ] Supplier score based on completed and evidenced on-platform transactions.

### P2 — durable retention
- [ ] Repeat procurement, saved carts/specifications, reorder and framework agreements.
- [ ] Buyer approval chains and supplier multi-user operations.
- [ ] Subscription/lead products with transparent pricing and value.
- [ ] Analytics for quote response, fulfillment, delivery reliability, and dispute rates.

## Product acceptance rule

A feature is not complete merely because its page exists. For each workflow, verify that (a) the right parties can complete it inside AlatHub, (b) unrelated users cannot see it, (c) commercial changes are versioned, (d) contact data is not unnecessarily exposed, and (e) an audit trail exists. Anti-bypass effectiveness must be measured after launch using privacy-respecting aggregate indicators, not assumed from UI masking alone.


## Status implementasi percakapan internal — RC11
Fondasi percakapan internal telah ditambahkan:
- Thread RFQ tersedia bagi buyer pemilik RFQ dan supplier yang telah mengirim quotation pada RFQ tersebut.
- Thread order tersedia bagi buyer dan supplier yang tercatat sebagai pihak order.
- Pemeriksaan akses dilakukan di server berdasarkan pasangan pihak transaksi; ID thread yang ditebak akun lain menghasilkan akses tidak ditemukan.
- Pesan dibatasi 4.000 karakter dan tersimpan bersama konteks RFQ/order, pengirim, serta timestamp.
- Pola awal nomor telepon Indonesia, email, akun sosial, dan URL/short-link kontak ditolak sebelum penyimpanan. Isi pesan yang ditolak tidak disimpan; audit hanya menyimpan kode alasan.
- Menu Pesan tersedia untuk menemukan thread transaksi.

Belum selesai: real-time transport, lampiran dan pemeriksaan malware, deteksi obfuscation multi-lingual yang lebih luas, moderasi manusia/banding, pencatatan kunjungan lokasi, serta otorisasi anggota perusahaan secara penuh. Regex bukan kontrol sempurna; jangan mengiklankan fitur ini sebagai jaminan anti-bypass.


### Pencatatan kunjungan lokasi
- Buyer atau supplier yang menjadi pihak pada thread RFQ/order dapat mengajukan lokasi, tanggal/waktu WIB, dan tujuan inspeksi.
- Jadwal disimpan dalam catatan transaksi; mitra menerima notifikasi in-app.
- Kunjungan lokasi, inspeksi unit, demo, dan koordinasi keselamatan tetap diperbolehkan. Fitur ini mendokumentasikan koordinasi, bukan melarang pertemuan langsung.
- Belum ada workflow persetujuan/penjadwalan ulang, check-in, daftar peserta, unggah berita acara, dan pencatatan hasil inspeksi.


## RC13 — Retensi transaksi untuk tim perusahaan
- Percakapan RFQ/order dan catatan kunjungan dapat diakses anggota aktif organisasi buyer/supplier yang menjadi pihak transaksi.
- Aksi kirim pesan dan pengajuan kunjungan dibatasi berdasarkan role; viewer tetap read-only.
- Notifikasi transaksi utama dikirim kepada seluruh anggota aktif organisasi yang terkait.
- Satu supplier organization hanya dapat memiliki satu klaim quotation untuk satu RFQ, sehingga tim supplier tidak membuat penawaran paralel melalui akun anggota yang berbeda.
- Dashboard dan riwayat transaksi utama menggunakan cakupan anggota aktif organisasi; status anggota suspended segera menghilangkan akses.
- Dokumen verifikasi perusahaan dibatasi pada role supplier yang berwenang.

Batasan: mekanisme ini mengurangi fragmentasi dan mendorong tim tetap bekerja di platform, tetapi tidak dapat menjamin buyer/supplier tidak pernah berkomunikasi atau bertransaksi di luar AlatHub. Pemantauan, moderasi, audit, layanan transaksi, dan manfaat komersial tetap harus menjadi lapisan retensi.


## RC14 — bukti pemenuhan order di dalam AlatHub
- Supplier mencatat pengiriman, ekspedisi/armada, nomor referensi, estimasi tiba, dan perubahan status.
- Buyer mencatat goods receipt (diterima, sebagian, atau ditolak) beserta alasan/catatan.
- Riwayat status pengiriman append-only dan dapat dilihat oleh anggota aktif kedua perusahaan.
- Supplier tidak dapat menandai order selesai sebelum seluruh pengiriman aktif memiliki catatan goods receipt dari buyer.
- Nomor kontak dan tautan pribadi tidak boleh dimasukkan ke kolom ekspedisi/referensi.

Kontrol ini meningkatkan dokumentasi dan akuntabilitas pemenuhan, tetapi belum memverifikasi status fisik melalui API ekspedisi atau bukti foto/BAST. Pencatatan pengguna tetap memerlukan audit dan mekanisme penyelesaian sengketa.


## RC15 — layanan purna jual
- Klaim garansi terikat pada order dan ketentuan garansi dari quotation yang diterima.
- Buyer mengajukan klaim melalui AlatHub; supplier mencatat pemeriksaan, keputusan, dan penyelesaian.
- Hanya anggota aktif perusahaan buyer dan supplier terkait yang dapat membaca/mengelola klaim sesuai role.
- Event status dan catatan klaim disimpan sebagai audit append-only.

Layanan purna jual menambah alasan kedua pihak untuk kembali ke AlatHub setelah transaksi. Ini belum menggantikan inspeksi independen, bukti foto/video, prosedur RMA, SLA, dan mediasi sengketa.


## RC16 — dokumentasi invoice dalam platform
- Invoice komersial supplier ditautkan ke order dan dibatasi oleh sisa nilai quotation/PO yang diterima.
- Buyer mengakui atau menyengketakan invoice melalui AlatHub.
- Supplier dapat membatalkan invoice yang belum diakui dengan alasan yang tercatat; invoice pengganti dapat diterbitkan dengan nomor baru.
- Nomor invoice unik pada tingkat organisasi supplier.
- Event invoice disimpan append-only.

Ini menjaga dokumen tagihan dan keputusan komersial tetap tercatat. Pembayaran belum diintegrasikan; jangan menyatakan invoice telah dibayar hanya karena buyer mengakui invoice.


## RC17 — cakupan moderasi kontak
Filter awal diterapkan pada input listing, RFQ, quotation, percakapan, jadwal kunjungan, pengiriman, sengketa, klaim garansi, dan catatan invoice. Isi yang terdeteksi tidak disimpan pada alur tersebut. Filter menggunakan pola untuk email, nomor telepon Indonesia, beberapa handle sosial, dan URL/short-link.

**Batasan penting:** ini bukan jaminan anti-bypass. Angka teknis/part number dapat menghasilkan false positive; kontak yang disamarkan atau ditulis dalam bentuk yang tidak dikenal dapat lolos. Dokumen dan gambar belum dipindai dengan OCR, malware scanning, atau human moderation. Jangan mengklaim bahwa semua informasi kontak atau transaksi luar platform dapat dicegah.


### Audit atas upaya berbagi kontak
Ketika filter menolak konten, AlatHub menyimpan konteks alur, ID pelaku, kode alasan, dan waktu tanpa menyimpan teks yang ditolak. Metadata ini membantu audit dan evaluasi filter. Metadata moderasi tetap merupakan data aktivitas akun dan harus dilindungi dengan akses admin yang terbatas.


### Mediasi invoice
Invoice yang disengketakan dapat masuk ke antrean mediasi admin. Keputusan acknowledged/void dicatat dalam event log dan diberitahukan kepada kedua perusahaan. Mediasi platform tidak menggantikan pemeriksaan pajak, akuntansi, atau proses hukum para pihak.
