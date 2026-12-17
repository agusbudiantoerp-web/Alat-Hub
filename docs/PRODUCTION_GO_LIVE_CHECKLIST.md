# AlatHub — Production Go-Live Checklist

Gunakan checklist ini bersama pemilik deployment dan operator. Jangan menandai item selesai hanya karena file konfigurasi ada di GitHub.

## A. Repository dan quality gate
- [ ] Branch/commit release ditentukan dan source ditinjau.
- [ ] GitHub Actions memperoleh runner; compile dan seluruh pytest selesai dengan status sukses.
- [ ] Hosting memeriksa `/health` untuk database readiness; `/health/live` hanya dipakai untuk process liveness.
- [ ] Integration test PostgreSQL dan E2E buyer → supplier → admin → order → payment → dispute/refund dijalankan.
- [ ] Uji konkurensi pembayaran/refund: order dan payment row terkunci konsisten, refund kumulatif tidak melewati pembayaran, referensi duplikat menghasilkan konflik terkendali, dan audit trail tercatat.
- [ ] Uji konkurensi lifecycle: perubahan status, unggah dokumen, dan update fulfillment terserialisasi terhadap pembayaran/refund pada PostgreSQL.
- [ ] Uji konkurensi sengketa: pembukaan sengketa dan keputusan admin terserialisasi dengan lifecycle order; verifikasi tidak ada keputusan sengketa yang tertimpa request bersamaan.
- [ ] Negative test sengketa: buyer/supplier tidak dapat memutus sengketa sebagai admin; keputusan final tidak dapat ditimpa pengiriman ulang atau request usang.
- [ ] Negative authorization tests: user dari company lain, role salah, user suspended/nonaktif oleh perusahaan, akses dokumen dan invoice.
- [ ] Uji invoice idempotent/concurrent pada PostgreSQL: dua GET pertama bersamaan tidak membuat invoice atau snapshot OrderItem ganda; akses dokumen menggunakan pasangan order_id/document_id dan menolak ID dokumen dari order lain.
- [ ] Uji race compliance perusahaan: penerimaan undangan vs suspend/reject, revoke undangan vs accept, serta dua keputusan admin verify/reject/suspend/restore pada PostgreSQL.
- [ ] Security review seluruh POST/write routes, CSRF, input/contact guard, rate limit, file upload, dan exports.
- [ ] Dependensi ditinjau dan vulnerability scan dilakukan.

## B. Infrastruktur dan konfigurasi
- [ ] PostgreSQL production dibuat; koneksi dan migration graph diverifikasi. Aplikasi menolak SQLite saat berjalan dalam mode production.
- [ ] Skema database existing diaudit sebelum migration; jangan menganggap baseline mengubah kolom.
- [ ] Redis shared tersedia dan `RATELIMIT_STORAGE_URI` memakai Redis/TLS yang benar.
- [ ] Private S3-compatible bucket dibuat; public access diblokir, lifecycle/retention dan backup ditetapkan. Custom endpoint wajib HTTPS.
- [ ] Access key disimpan di secret manager/hosting env, tidak di repository atau log.
- [ ] ClamAV daemon reachable dari web service; adapter INSTREAM diuji untuk respons clean, malware FOUND, respons invalid, dan scanner unavailable; scan EICAR dilakukan dalam lingkungan terkendali.
- [ ] `SECRET_KEY` kuat dan unik; HTTPS, secure cookies, domain, email/support ownership ditetapkan.
- [ ] `PUBLIC_BASE_URL` menunjuk origin HTTPS resmi; email undangan anggota dan reset password diuji dengan Host header tidak tepercaya dan tetap menghasilkan tautan ke origin kanonis, bukan host dari request.
- [ ] Monitoring, error alert, resource limits, uptime check, dan log retention dikonfigurasi.
- [ ] Pastikan hanya satu scheduler aktif untuk reservasi stok dan email outbox: Compose `mail-worker` atau cron alternatif, tidak keduanya. Verifikasi log worker dan status antrean email pada staging.

## C. Data, recovery, and operations
- [ ] Backup PostgreSQL dan object storage terjadwal.
- [ ] Restore drill dilakukan ke lingkungan terpisah dan hasilnya diverifikasi.
- [ ] Runbook incident, credential rotation, malware response, user report, dispute escalation, dan rollback disiapkan.
- [ ] Privacy policy, terms buyer/supplier, payment/refund terms, data retention, dan contact/support channel disetujui.
- [ ] Admin bootstrap dilakukan dengan password kuat; tidak ada demo/admin default.
- [ ] Uji smoke pada staging: register, verify company, publish listing, RFQ, quote, accept, order, upload/download, payment review, dispute, refund.
- [ ] Periksa bahwa kontak tidak tampil di halaman publik, notifikasi, CSV, metadata dokumen, maupun nama file upload (foto listing, bukti rental, bukti pengiriman, dan dokumen order).
- [ ] Uji contact guard dengan email/telepon/URL yang di-obfuscate, percent/HTML encoded, IDN, Unicode full-stop, zero-width characters, dan variasi penulisan bahasa Indonesia.
- [ ] Moderasi manual foto listing dan bukti visual untuk kartu nama, nomor telepon, alamat email, QR code, atau tautan eksternal; text guard tidak melakukan OCR/QR decoding.

## D. Release decision
- [ ] Semua blocker keamanan dan data selesai.
- [ ] Owner bisnis, operator, dan reviewer menyetujui go-live.
- [ ] Deploy production dan smoke test sukses; commit SHA dan waktu deployment dicatat.
- [ ] Rollback path terbukti.

**Catatan:** source menyediakan Midtrans Snap checkout dan transfer bank manual, tetapi transaksi live belum disetujui sebelum merchant onboarding, credential production, webhook, sandbox acceptance, dan rekonsiliasi operasional selesai. AlatHub bukan escrow dan tidak melakukan automatic supplier payout; refund dan settlement komisi dicatat admin setelah dana diproses di luar platform. Contact filtering mengurangi kebocoran tetapi tidak menjamin buyer dan supplier tidak akan bypass. Jangan mengiklankan jaminan yang belum disediakan sistem.

- [ ] Uji race moderasi listing pada PostgreSQL: pause/resubmit supplier berhadapan dengan publish/reject admin; pastikan hanya satu transisi sah yang tersimpan dan audit trail konsisten.
- [ ] Uji race compliance listing pada PostgreSQL: pembuatan/resubmit/publish listing harus mengunci dan membaca ulang Company; suspend/reject perusahaan yang menang lock lebih dahulu tidak boleh meninggalkan listing baru yang dapat dipublikasikan.
- [ ] Uji pengiriman ulang keputusan moderasi listing: publish/reject atas listing yang sudah berubah status harus menghasilkan konflik tanpa audit event duplikat.
- [ ] Uji race publikasi RFQ vs suspend/reject buyer dan pengiriman undangan RFQ vs suspend/reject supplier pada PostgreSQL; setiap aksi harus membaca ulang status compliance setelah lock dan menolak aksi yang tidak lagi memenuhi syarat.
- [ ] Uji race fulfillment pada PostgreSQL: create/update delivery, goods receipt, warranty claim/response vs cancel/complete order, payment review, dan refund; semua mutasi harus mengunci parent order lebih dahulu lalu row turunan.

- [ ] Uji race RFQ pada PostgreSQL: suspend buyer vs award/keputusan quote, suspend supplier vs pengiriman quote/decline undangan, serta penutupan RFQ vs undangan/quote; setiap write harus mengunci RFQ lebih dahulu lalu Company terkait dan membaca ulang status compliance.
- [ ] Uji race undangan tim pada PostgreSQL: dua undangan email sama dan suspend perusahaan vs pembuatan undangan; pastikan unique partial index mencegah duplikasi dan konflik ditangani tanpa HTTP 500.
- [ ] Uji settlement komisi bersamaan dengan perubahan lifecycle order pada PostgreSQL; seluruh write ledger harus mengunci Order lalu CommissionLedger, dan mismatch supplier pada ledger harus menolak settlement maupun statement.
- [ ] Negative test pembayaran: pengajuan konfirmasi hanya boleh pada order `created`/`supplier_confirmed`; request setelah fulfillment dimulai/selesai atau setelah refund tercatat harus ditolak.

### Audit isolasi tenant dan permukaan publik — 28 November 2026

- [ ] Verifikasi ulang pada PostgreSQL bahwa order detail, invoice, delivery, warranty, dispute, order messages, updates, pembayaran, dan dokumen privat menolak perusahaan di luar buyer/supplier yang terkait.
- [ ] Verifikasi bahwa unduhan dokumen selalu membatasi pasangan order_id + document_id sebelum mengakses private object storage.
- [ ] Verifikasi marketplace hanya menampilkan listing published milik perusahaan verified; profil supplier publik hanya menampilkan listing aktif dan tidak menampilkan email/telepon.
- [ ] Verifikasi RFQ messaging hanya tersedia bagi buyer, supplier eligible saat RFQ open, atau supplier pemenang setelah award; uji invitation withdrawn/declined/expired dan perubahan compliance perusahaan.
- [ ] Verifikasi laporan operasional dan audit CSV hanya dapat diakses admin, aman dari formula injection, dan tidak mengekspor isi pesan privat atau uraian sengketa.
- [ ] Jalankan negative tests lintas perusahaan dan seluruh kombinasi role internal untuk setiap sensitive read/write endpoint; cakupan saat ini belum merupakan audit route menyeluruh.

Catatan audit sumber 28 November 2026 tersedia pada docs/SECURITY_REVIEW.md. Review mencatat cakupan kontrol dan regression test yang telah ada, tetapi bukan penetration test dan bukan bukti pengujian telah lulus.

- [ ] CI kini menjalankan suite pytest dua kali: SQLite untuk regression baseline dan PostgreSQL 16 untuk menguji jalur aplikasi pada backend produksi. Fixture aplikasi memakai ALATHUB_TEST_DATABASE_URL untuk pemilihan backend; hasil PostgreSQL tetap belum terverifikasi sampai runner aktif menyelesaikan seluruh test.

**Status go-live tetap NO-GO** sampai CI memperoleh runner dan seluruh langkah migration/schema/compile/pytest sukses, concurrency matrix PostgreSQL 16 selesai, serta infrastruktur, backup/restore, monitoring, dukungan, dan dokumen legal siap. Run 46117364899 untuk source HEAD `88e8b6cd929190761abe9711aac2110c75113374` berakhir failure pada kedua job matrix (Python 3.11 dan 3.12), tetapi GitHub mengembalikan `steps: null` dan `logs_url: null`; hasil tersebut tidak boleh ditafsirkan sebagai kegagalan pytest atau keberhasilan test. Periksa ketersediaan/entitlement GitHub-hosted runner sebelum mengubah kode aplikasi atau mengulang workflow.


- [ ] Admin member status race: perubahan status anggota memakai lock Company -> User; uji restore/suspend anggota bersamaan dengan suspend/restore perusahaan pada PostgreSQL. Pastikan status perusahaan non-verified tidak dapat menghasilkan akun anggota aktif.

- [ ] Uji kegagalan commit metadata dokumen: setelah file privat tersimpan, simulasi kegagalan SQL harus me-rollback metadata/audit/notifikasi dan menghapus objek privat agar tidak ada orphan.
- [ ] Uji isolasi notifikasi lintas akun: inbox hanya menampilkan notifikasi penerima aktif; POST tandai-dibaca untuk ID milik akun lain harus 404 dan tidak mengubah status notifikasi.
- [ ] Uji konfigurasi cookie sesi production: `FLASK_ENV=production` menghasilkan `SESSION_COOKIE_SECURE=True`, dengan override eksplisit hanya untuk test yang memang memerlukannya.
- [ ] Uji race pesan RFQ pada PostgreSQL: suspend/reject perusahaan pengirim vs POST pesan; route harus mengunci RFQ lalu Company pengirim, membaca ulang status verified dan kelayakan peserta setelah lock, serta tidak membuat pesan/notifikasi/audit untuk pengirim non-verified.


### Pembaruan protokol pemindai dokumen — 28 November 2026

- ClamAV INSTREAM adapter sekarang membaca jawaban NUL-terminated dengan batas 4 KiB; tidak lagi menunggu newline/EOF.
- Regression fixtures mencakup clean, malware FOUND, response invalid, terminator hilang, dan framing payload per-chunk 64 KiB dengan panjang network-byte-order.
- Commit implementation: `4dab22698c238c995f7e2a0863824f2e632d3a07`, delimiter correction: `00f0f8b80b13ac9ba147d2577f1cd2c0b3932ab7`; wire regression test: `a7b04fc0585ebc749b5515a65a98a3a907da260c`, NUL fixture correction: `c05c693eaac1a9d86d7c3940926274cbcbc9b5cd`.
- Kode dan tes telah terintegrasi; hasil eksekusi belum tersedia karena Actions job runner tidak dialokasikan.


### Latest CI runner check — 28 November 2026

Latest runs inspected: `46117569761`, `46117565715`, and `46117554459`. Both matrix jobs report failure with `runner_id=0`, no steps, and no logs URL; the job-log endpoint reports no stored log. This is a pre-runner infrastructure result, not a failing test report. Migration, schema validation, compile, SQLite pytest, and PostgreSQL pytest are all still **unverified**. Track owner action in [GitHub issue #3](https://github.com/agusbudiantoerp-web/Alat-Hub/issues/3). Keep release NO-GO until runner allocation is restored and every CI step passes.

### CI status update — 28 November 2026, commit 810bc23

The ClamAV INSTREAM regression tests now assert the protocol's NUL-terminated reply, chunk framing (64 KiB), empty payload terminator, malware rejection, malformed/truncated/oversized reply rejection, and fail-closed behavior. GitHub Actions run [46119341443](https://github.com/agusbudiantoerp-web/Alat-Hub/actions/runs/46119341443) was triggered for this commit, but both Python matrix jobs ended before runner allocation (runner_id=0, no steps). This provides no pytest result. Do not mark the tests as passed or failed; they remain unexecuted pending GitHub-hosted runner availability. Go-live remains NO-GO.


### Klarifikasi integrasi pembayaran — 29 November 2026

Catatan lama di atas yang menyebut pembayaran hanya pencatatan manual sudah **disupersesi** oleh integrasi Midtrans Snap pada source saat ini. Buyer checkout dapat membuat transaksi Snap; webhook diverifikasi dengan signature SHA-512, status direkonsiliasi melalui API provider, dan event diproses secara idempotent. Pembayaran hanya dikonfirmasi dari status provider yang diterima, bukan dari redirect browser.

Namun, integrasi source **belum berarti gateway siap live**. Merchant approval, server key, konfigurasi URL webhook, sandbox acceptance, pengujian expiry/retry/refund, dan rekonsiliasi operasional masih wajib. Manual bank-transfer verification tetap tersedia sebagai jalur terpisah. AlatHub bukan escrow dan tidak melakukan payout supplier otomatis.

Rental date-range booking, supplier confirmation/capacity locking, tarif harian/mingguan/bulanan, cancellation reason, serta bukti handover/return privat juga sudah ada pada source; seluruh alur tetap harus diuji pada PostgreSQL staging sebelum rilis.


## Password recovery acceptance
- [ ] Apply migration 0026_password_reset_tokens after a verified backup; schema check confirms password_reset_token indexes and user.auth_version.
- [ ] Confirm known and unknown email requests return indistinguishable user-facing responses and are rate-limited.
- [ ] Confirm SMTP delivers the reset link through the transactional outbox and the URL uses the official HTTPS domain.
- [ ] Confirm reset tokens are stored only as hashes, expire after 30 minutes, are single-use, and a newer request invalidates earlier tokens.
- [ ] Confirm password reset enforces 12–256 characters, writes an audit event, and invalidates other browser sessions.
- [ ] Confirm reset pages return no-store and no-referrer headers.


## Status reconciliation — 3 December 2026

The historical CI runner-allocation notes earlier in this document (runs 46117364899, 46117569761, 46117565715, 46117554459, and 46119341443) describe the runner outage at the time they were written. They are retained as historical incident records and are **not the current CI status**. The current repository and feature-branch checks have since completed successfully:

- Mainline baseline: the repository audit records successful main CI [run 46864433010](https://github.com/agusbudiantoerp-web/Alat-Hub/actions/runs/46864433010) on Python 3.11 and 3.12, with application CI covering SQLite/PostgreSQL integration and fresh migration/schema checks.
- PR #6 site visits, head `bcdaf52228b9adafc1a4148a2c52ed344f930257`: [run 46991853030](https://github.com/agusbudiantoerp-web/Alat-Hub/actions/runs/46991853030) passed on Python 3.11 and 3.12.
- PR #9 order reviews, head `97ce8108b77e212b524862c9ec3bacb147f78b55`: [run 46995727508](https://github.com/agusbudiantoerp-web/Alat-Hub/actions/runs/46995727508) passed on Python 3.11 and 3.12. It remains draft and stacked on PR #6 because migration 0033 depends on migration 0032.
- PR #10 documentation-only update, head `4a1bcbc789b58b79854f87771bbfb9fc6924307b`: [run 47004614067](https://github.com/agusbudiantoerp-web/Alat-Hub/actions/runs/47004614067) passed on Python 3.11 and 3.12.

These results supersede only the old runner-allocation status; they do **not** satisfy staging, concurrency, restore, security, legal, or operational acceptance. PR #6/#9/#10 are not evidence of an integrated release or deployment. Keep all applicable release checklist items unchecked until verified against the exact integrated release SHA in staging, with operator, timestamp, and evidence recorded. Public production remains **NO-GO**.

### Midtrans reversal handling — 13 December 2026

- Canonical Midtrans `deny` after a previously verified payment, and `cancel` after capture, are treated as provider reversals: the payment is no longer counted as verified funds, its historical `paid_at` is retained, and an urgent admin audit/notification/email is created. The order is not silently reopened or cancelled; an operator must review funds and fulfillment immediately.
- Repeated provider snapshots remain idempotent, but a previously seen status is re-applied when the canonical transaction moves through an intervening state and later returns to that status (for example, settlement → deny → settlement → deny).
- Regression coverage is added to `tests/test_app_workflows.py` for settlement, stale expire, reversal to deny, repeated status cycles, retained audit timestamp, admin escalation, and recovery when the reversal webhook is missed.
- Admin can manually reconcile a previously verified Midtrans payment. The scheduled worker rechecks verified receipts for 30 days after `paid_at`; the provider inquiry cursor prevents rechecking the same row more frequently than the stale threshold. Migration `0036_midtrans_verified_reversal_monitoring` widens the partial reconciliation index.
- This source/test/migration change is committed on `integration/alathub-v1`; it remains unverified until the exact-head CI migration and SQLite/PostgreSQL suites execute and pass. Sandbox acceptance must explicitly exercise a missed reversal webhook followed by worker/admin status inquiry before live activation.
