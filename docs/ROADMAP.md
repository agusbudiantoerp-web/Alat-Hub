# AlatHub — Status Implementasi dan Release Gate

Status repository: 28 November 2026. Ini adalah ringkasan implementasi yang terlihat pada branch `main`, bukan sertifikasi keamanan atau bukti deployment produksi.

## Fondasi marketplace yang tersedia

- Registrasi/login buyer dan supplier, password hashing, role authorization, CSRF, rate limit login, secure cookies, dan production secret enforcement. Bootstrap administrator CLI memvalidasi email dan membatasi panjang nama perusahaan/kota sebelum meminta password atau menulis data.
- Verifikasi, penolakan, suspend/restore perusahaan dan member; listing hanya dipublikasikan setelah review admin dan perusahaan terverifikasi.
- Katalog alat berat, rental, dump truck, dan spare part; pencarian/filter; harga indikatif/stok; area layanan supplier.
- RFQ buyer, supplier matching, undangan supplier khusus yang tervalidasi dan diaudit, penawaran/revisi/validity, quote comparison, keputusan buyer, dan pembuatan order. Pengiriman/revisi penawaran serta keputusan buyer memakai penguncian RFQ-first yang sama dengan penutupan dan award untuk mencegah race condition pada PostgreSQL.
- Pesan RFQ/order dalam platform, notifikasi internal, audit trail, status order, milestone, sengketa, proforma invoice, dan dokumen privat peserta order. Sengketa aktif mendukung diskusi tercatat buyer–supplier–admin melalui migrasi 0020, dengan isolasi peserta order, notifikasi, audit log, dan penutupan diskusi setelah keputusan final.
- Pembayaran manual: buyer submit referensi dan bukti, admin mencocokkan mutasi lalu verifikasi/menolak. Refund manual dicatat setelah transfer aktual; order/milestone dikunci setelah refund dimulai. Tidak ada gateway, escrow, payout, atau transfer otomatis.
- Ledger komisi supplier dengan snapshot tarif, status due, waiver, dan pencatatan pembayaran manual.
- Admin dashboard, antrean verifikasi/listing/sengketa, laporan CSV terbatas, dan dashboard kinerja supplier berbasis transaksi platform.
- Multi-user satu perusahaan: jabatan internal Owner/Admin/Procurement/Finance/Staff dipisahkan dari role bisnis buyer/supplier/admin; Owner/Admin dapat membuat undangan sekali pakai berbatas waktu 3 hari, membatalkan undangan, melihat anggota/undangan, serta menonaktifkan/mengaktifkan kembali akses anggota non-owner. Flag akses perusahaan terpisah dari suspensi platform dan semua perubahan diaudit. Migrasi 0012 menambahkan `company_member_active`; owner/admin dapat menonaktifkan anggota non-owner, Admin tidak dapat menonaktifkan Owner/Admin lain, dan notifikasi tidak lagi dikirim ke anggota yang di-offboard. Password anggota dibuat saat menerima tautan, token disimpan sebagai hash, expiry dinormalisasi UTC lintas database, dan seluruh lifecycle undangan diaudit. Matriks aksi yang saat ini ditegakkan: Owner/Admin memiliki akses operasional perusahaan; Procurement dapat membuat/mengelola RFQ, listing, penawaran, pesan, keputusan quote, order, dan klaim buyer; Finance dapat mengajukan pembayaran, mengunggah dokumen, dan mengajukan sengketa pembayaran tetapi tidak dapat membuat RFQ atau mengirim pesan RFQ/order; Staff dapat menjalankan fulfillment, milestone, pesan order, dokumen, respons klaim supplier, dan penerimaan barang, tetapi tidak dapat membuat RFQ, mengundang anggota, membatalkan order, mengonfirmasi order selesai, atau mengonfirmasi penyelesaian klaim buyer. Konfirmasi komersial akhir dibatasi ke Owner/Admin/Procurement. Akses baca detail tetap berbasis keanggotaan perusahaan yang menjadi peserta. Matriks ini masih perlu negative tests lengkap untuk semua endpoint dan audit berkala.
- Dokumen PDF/JPG/PNG dibatasi 8 MB, signature-check, contact guard pada nama file/keterangan, ClamAV INSTREAM sebelum storage, private object storage S3-compatible, kontrol akses participant, unduhan attachment, dan no-store cache untuk sesi terautentikasi.
- Production config guard untuk PostgreSQL terkelola, shared Redis rate-limit, bucket privat, credentials, HTTPS custom storage endpoint, dan ClamAV host. Render blueprint menjalankan Alembic sebelum Gunicorn.

## Kontrol bypass transaksi dan batasnya

- Profil/listing publik tidak menampilkan kontak langsung; komunikasi RFQ/order diarahkan melalui platform.
- Filter teks kontak diperluas untuk variasi tautan pesan tersamar (mis. `wa dot me` / `t dot me`), format Unicode/HTML/percent-encoding, serta nomor telepon yang dieja sebagai rangkaian kata angka Indonesia/Inggris dengan awalan nomor yang masuk akal. Ini tetap kontrol heuristic dan perlu pengujian adversarial berkelanjutan.
- Buyer dapat mengundang supplier yang terverifikasi, memiliki listing kategori yang cocok, dan melayani provinsi RFQ. Undangan dicatat unik per RFQ/supplier, status lifecycle memiliki timestamp, diaudit, dan dikirim sebagai notifikasi internal; supplier dapat menolak, buyer dapat membatalkan undangan belum dijawab, dan penutupan RFQ mengakhiri undangan yang masih pending tanpa membuka kontak langsung.
- Alasan moderasi administrator disaring sebelum disimpan; notifikasi disaring terpusat dan hanya boleh menaut ke path internal aplikasi.
- Filter teks kontak berlaku pada field yang sudah dipasang, termasuk nama pengangkut, referensi pelacakan, catatan status pengiriman, dan catatan penerimaan barang. Regresi pengujian menolak kontak pada empat field fulfillment tersebut sebelum data disimpan. Filter adalah heuristic, bukan jaminan; field baru harus ditinjau dan diberi filter serta authorization.
- OCR/QR, analisis gambar/PDF untuk kontak, dan moderasi visual belum tersedia. Pengguna tetap dapat berusaha bertransaksi di luar platform; mitigasi perlu insentif, layanan, dispute support, dan nilai transaksi platform, bukan filter saja.
- Pembayaran manual belum memberikan perlindungan escrow atau konfirmasi bank otomatis.

- Audit lanjutan workspace order: detail, proforma invoice, pengiriman/penerimaan, garansi, sengketa, dan unduhan dokumen memeriksa keanggotaan perusahaan peserta sebelum menampilkan data; unduhan juga memverifikasi bahwa dokumen benar-benar milik order pada URL. Administrator platform memiliki akses dukungan lintas-order yang eksplisit pada detail/invoice/dokumen, tetapi tidak diberi tautan/form tindakan khusus peserta pada detail order. Pemeriksaan ini adalah review kode, bukan pengganti regression test lintas-perusahaan dan role matrix pada runner.

- Matriks otorisasi internal Owner/Admin/Procurement/Finance/Staff didokumentasikan di `docs/ROLE_ACCESS_MATRIX.md`, mencakup RFQ, komunikasi, listing, pembayaran, fulfillment, milestone, order, sengketa, dan garansi. Dokumen tersebut secara eksplisit membedakan hak baca dari hak POST dan mencatat kebutuhan negative tests parameterized; dokumentasi ini tidak dianggap sebagai bukti seluruh kombinasi role telah lulus.

- Regression test sengketa diperkuat: buyer peserta tidak dapat memanggil endpoint keputusan admin, keputusan final yang sudah tersimpan menolak pengiriman ulang dengan konflik, dan audit event tidak bertambah akibat request usang. Ini menguji batas otorisasi dan sifat terminal keputusan; hasil eksekusi tetap menunggu CI runner yang dapat diverifikasi.

- Regression test baru `test_order_workspace_and_actions_are_isolated_from_unrelated_buyer` menambahkan negative coverage untuk akses lintas perusahaan pada detail order, invoice, pengiriman, garansi, sengketa, pesan, milestone, status order, unggah dokumen, dan penerimaan barang. Test sudah di-commit tetapi belum dapat dinyatakan lulus sebelum runner CI menyediakan steps/log yang dapat diverifikasi.

### Pembaruan sengketa — 29 November 2026

- Ruang diskusi sengketa telah ditambahkan untuk buyer, supplier, dan admin. Riwayat pesan terlihat pada halaman sengketa peserta dan antrean admin; pesan baru menimbulkan notifikasi serta audit event.
- Migrasi 0020 menambah tabel `dispute_message` tanpa mengubah data sengketa lama. Pesan dibatasi 3.000 karakter, tidak boleh kosong, dan hanya dapat dikirim selama sengketa aktif.
- Regression tests mencakup diskusi tiga pihak, validasi pesan, isolasi perusahaan lain, antrean admin, dan penolakan pesan setelah sengketa selesai. Semua tetap menunggu runner CI yang benar-benar menjalankan steps.

## Masih menjadi release blockers

1. Jalankan seluruh pytest/compile suite pada runner yang benar-benar dialokasikan; workflow sekarang memeriksa migrasi fresh PostgreSQL 16 dua kali, tetapi hasil run setelah perubahan ini tetap harus sukses diverifikasi. Tambahkan integration tests PostgreSQL dan buyer–supplier–admin E2E.
2. Audit migrasi dan schema pada database target; baseline migration hanya membuat tabel yang belum ada dan bukan retrofit kolom untuk database lama.
3. Provision Redis, private S3-compatible storage, ClamAV yang reachable, PostgreSQL, secrets, backup, retention, monitoring, dan alerting.
4. Uji deploy Render dari awal, migrasi, health check, upload/download, dan restore backup; dokumentasikan rollback.
5. Lakukan security review route-by-route, authorization negative tests antar-company, contact-filter adversarial tests, dan review legal/privacy/terms/support.
6. Otorisasi role kini diterapkan pada jalur utama pesan RFQ/order, klaim garansi, status order, dokumen, milestone, sengketa, dan fulfillment. Masih perlu audit menyeluruh setiap endpoint (termasuk seluruh akses baca), negative tests lintas perusahaan untuk setiap objek, serta uji role matrix pada PostgreSQL. Koordinasi operasional pasca-award tanpa mengekspos kontak langsung, OCR/QR/image moderation, dan SLA/operational support masih perlu dikerjakan. Multi-item RFQ, per-item supplier quotation, perbandingan subtotal, snapshot order, dan invoice itemized sudah tersedia. Lifecycle undangan RFQ supplier (decline, buyer withdrawal, expiry saat RFQ ditutup) juga tersedia dan tercatat di audit log.
7. Putuskan/payment partner legal-compliant sebelum mengklaim gateway, escrow, settlement, atau refund otomatis.


- Regression coverage ditambahkan untuk security headers browser (nosniff, frame deny, referrer, CSP, permissions policy) dan `Cache-Control: no-store, private` pada workspace autentikasi. Test commit `2be4b67`; hasil eksekusi masih menunggu runner CI yang benar-benar menjalankan job.

- Penguatan validasi tujuan tautan notifikasi: selain menolak URL eksternal/protokol aktif, sekarang menolak backslash dan karakter kontrol untuk mencegah URL mirip authority serta header/control injection; regression cases ditambahkan.
- Notifikasi: endpoint POST “tandai semua dibaca” menandai hanya notifikasi milik pengguna aktif (query scoped pada recipient server-side), dengan regression test isolasi antar-akun. Implementasi dan test sudah masuk repository; status eksekusi tetap mengikuti runner CI yang dapat diverifikasi.

## Status CI dan deployment

GitHub Actions runs #496–#551, termasuk perubahan migrasi, fitur multi-user, pengujian otorisasi, dan pembatasan role tambahan, berakhir `failure` pada kedua matrix job. Rerun run #535 attempt 2 dan run #550 attempt 2 juga gagal; run #551 (ID 46086460696) kembali gagal pada kedua matrix job tanpa steps. API job melaporkan `steps` kosong dan tidak menyediakan log yang dapat dibaca (unduhan log mengembalikan BlobNotFound; pemeriksaan jobs run #551 juga menunjukkan steps dan logs_url kosong), sehingga penyebab failure belum dapat diisolasi dan belum ada bukti migrasi PostgreSQL, compile, atau pytest benar-benar berjalan. Status tetap BLOCKED/UNVERIFIED dan bukan bukti test suite lulus atau gagal. Perbaikan yang sudah masuk membuat migrasi 0009 kompatibel dengan baseline `metadata.create_all()` dan idempotent saat backfill. Migrasi 0010 juga kini memeriksa keberadaan expression index sebelum membuatnya: baseline metadata sudah membuat index tersebut pada database fresh, sedangkan database lama tetap mendapatkannya bila belum ada. Workflow menguji fresh PostgreSQL 16 migration dua kali, lalu menjalankan `tests/check_postgres_schema.py` sebagai pemeriksaan read-only atas revision Alembic 0012, tabel utama, kolom `company_role`/`company_member_active`, dan unique index refund/invitation sebelum compile dan pytest. Pemeriksaan baru ini di-commit (`58dea66` untuk script, `72c8c4a` untuk workflow); belum dapat diklaim lulus sampai GitHub Actions runner menjalankannya. Regression test baru menguji jalur baseline metadata, jalur schema lama tanpa index, dan pemanggilan migration berulang. Fitur multi-user menambahkan migrasi 0011–0012, undangan bertoken hash 3 hari, lifecycle revoke/accept/expire, role internal terpisah, offboarding anggota terpisah dari suspensi platform melalui migrasi 0012, serta pembatasan aksi procurement/finance/fulfillment. Regression tests untuk lifecycle undangan, role procurement/finance, penolakan revoke oleh Staff, penggunaan ulang token, inviter nonaktif/nonaktif oleh perusahaan, penolakan Staff pada konfirmasi akhir order/klaim, tampilan kontrol sesuai role, Finance read-only pada pesan order, offboarding/reactivation anggota, penolakan akses lintas perusahaan, notifikasi offboarding, re-invite setelah revoke, idempotensi migrasi, dan verifikasi bahwa formulir pengiriman/penerimaan tidak ditampilkan kepada Finance dan POST penerimaan ditolak HTTP 403, serta halaman RFQ Finance bersifat read-only dan menyembunyikan kontrol tutup RFQ, serta halaman detail order admin tidak menampilkan tautan/form tindakan khusus peserta transaksi, serta Finance supplier hanya melihat klaim garansi tanpa formulir respons dan POST respons ditolak HTTP 403, telah ditambahkan; semuanya belum dapat dinyatakan lulus karena runner tidak menyediakan log/steps. Pemilik repository perlu memeriksa Actions runner/entitlement dan billing, lalu rerun workflow setelah runner benar-benar tersedia.

`render.yaml` adalah blueprint konfigurasi, bukan bukti layanan telah diprovisikan atau deploy sukses. Aplikasi belum boleh disebut production-ready sampai release blockers di atas diverifikasi.

### Pembaruan audit 28 November 2026

- Memperketat validasi nominal refund: input Decimal yang sangat besar kini ditangani sebagai HTTP 400 terkontrol bila quantize melampaui presisi, bukan berpotensi menjadi HTTP 500.
- Menambahkan regression case 5.000 digit pada alur refund admin; validasi ini belum dapat dinyatakan lulus sampai workflow memperoleh runner dan menjalankan pytest.
- Commit implementasi: `6d067e3d8d92585ff03d49e581106f3875156846`; commit regression test: `ccf68df5b60c7a7df33715cbed82a5530b652b5a`.
- Tidak mengubah batas produk: refund tetap pencatatan manual setelah dana benar-benar ditransfer, bukan proses transfer otomatis.

- Audit tambahan: aksi admin untuk menandai komisi diterima dan membebaskan komisi kini mengambil row lock pada ledger, lalu memeriksa ulang status; regression test memastikan waiver tidak dapat diulang setelah status berubah. Perubahan ini tetap memerlukan CI yang benar-benar menjalankan pytest untuk validasi final.
- Commit: `241574bc88988aaecf3a2dd0e98f284a568b6f1a` (locking), `233e82fc6c0dbc5b41c87cd9a28e00416f2b1bb5` (test).

- Penguatan refund manual: endpoint kini mengunci order induk lalu me-refresh/mengunci payment row sebelum menghitung akumulasi refund, sehingga dua permintaan refund pada pembayaran yang sama terserialisasi di PostgreSQL. Konflik unique reference pada saat flush ditangani sebagai HTTP 409, bukan error server. Tetap bukan transfer otomatis; operator wajib memastikan dana benar-benar dikirim dan bukti bank direkonsiliasi.
- Konsistensi transaksi diperkuat dengan penguncian row order pada perubahan status, unggah dokumen, dan update fulfillment. Jalur ini berbagi lock order yang sama dengan pengajuan/verifikasi pembayaran dan pencatatan refund agar perubahan lifecycle tidak saling mendahului pada PostgreSQL. Pembuatan sengketa dan keputusan admin atas sengketa kini juga memakai urutan lock order-first lalu dispute, agar perubahan status sengketa terserialisasi dengan lifecycle order pada PostgreSQL. Regression test alur keputusan admin memeriksa status, timestamp, dan audit trail; hasil eksekusinya tetap menunggu runner. Pembuatan sengketa dan keputusan admin atas sengketa kini juga memakai urutan lock order-first lalu dispute, agar perubahan status sengketa terserialisasi dengan lifecycle order pada PostgreSQL.


### Company membership and compliance transition serialization
- Invitation acceptance now refreshes and locks the target company after locking the invitation, then checks current compliance state and inviter eligibility before creating a user. An invitation cannot be accepted against a company already suspended or rejected.
- Invitation revocation locks the invitation row; member access changes lock and refresh the target user row.
- Admin verify/reject/suspend/restore operations lock and refresh the company row, serializing competing compliance decisions. PostgreSQL integration verification remains a release gate.
- Regression coverage verifies that a pending invitation does not create a user after the company becomes suspended.


### Listing moderation consistency
- Supplier pause/resubmit and admin publish/reject actions now lock and refresh the listing row before checking its current state. This prevents stale moderation submissions from overwriting a prior decision on PostgreSQL.
- Regression coverage verifies that a rejected listing cannot subsequently be published or rejected again through stale requests. SQLite tests cover state guards; PostgreSQL race verification remains a release gate.
