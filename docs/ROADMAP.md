# AlatHub — Status Implementasi dan Release Gate

Status repository: 28 November 2026. Ini adalah ringkasan implementasi yang terlihat pada branch `main`, bukan sertifikasi keamanan atau bukti deployment produksi.

## Fondasi marketplace yang tersedia

- Registrasi/login buyer dan supplier, password hashing, role authorization, CSRF, rate limit login, secure cookies, dan production secret enforcement. Bootstrap administrator CLI memvalidasi email dan membatasi panjang nama perusahaan/kota sebelum meminta password atau menulis data.
- Verifikasi, penolakan, suspend/restore perusahaan dan member; listing hanya dipublikasikan setelah review admin dan perusahaan terverifikasi.
- Katalog alat berat, rental, dump truck, dan spare part; pencarian/filter; harga indikatif/stok; area layanan supplier.
- RFQ buyer, supplier matching, undangan supplier khusus yang tervalidasi dan diaudit, penawaran/revisi/validity, quote comparison, keputusan buyer, dan pembuatan order. Pengiriman/revisi penawaran serta keputusan buyer memakai penguncian RFQ-first yang sama dengan penutupan dan award untuk mencegah race condition pada PostgreSQL.
- Pesan RFQ/order dalam platform, notifikasi internal, audit trail, status order, milestone, sengketa, proforma invoice, dan dokumen privat peserta order.
- Pembayaran manual: buyer submit referensi dan bukti, admin mencocokkan mutasi lalu verifikasi/menolak. Refund manual dicatat setelah transfer aktual; order/milestone dikunci setelah refund dimulai. Tidak ada gateway, escrow, payout, atau transfer otomatis.
- Ledger komisi supplier dengan snapshot tarif, status due, waiver, dan pencatatan pembayaran manual.
- Admin dashboard, antrean verifikasi/listing/sengketa, laporan CSV terbatas, dan dashboard kinerja supplier berbasis transaksi platform.
- Multi-user satu perusahaan: jabatan internal Owner/Admin/Procurement/Finance/Staff dipisahkan dari role bisnis buyer/supplier/admin; Owner/Admin dapat membuat undangan sekali pakai berbatas waktu 3 hari, membatalkan undangan, dan melihat anggota/undangan. Password anggota dibuat saat menerima tautan, token disimpan sebagai hash, expiry dinormalisasi UTC lintas database, dan seluruh lifecycle undangan diaudit. Matriks aksi yang saat ini ditegakkan: Owner/Admin memiliki akses operasional perusahaan; Procurement dapat membuat/mengelola RFQ, listing, penawaran, pesan, keputusan quote, order, dan klaim buyer; Finance dapat mengajukan pembayaran, mengunggah dokumen, dan mengajukan sengketa pembayaran tetapi tidak dapat membuat RFQ atau mengirim pesan RFQ/order; Staff dapat menjalankan fulfillment, milestone, pesan order, dokumen, respons klaim supplier, dan penerimaan barang, tetapi tidak dapat membuat RFQ, mengundang anggota, atau membatalkan order. Akses baca detail tetap berbasis keanggotaan perusahaan yang menjadi peserta. Matriks ini masih perlu negative tests lengkap untuk semua endpoint dan audit berkala.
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

## Masih menjadi release blockers

1. Jalankan seluruh pytest/compile suite pada runner yang benar-benar dialokasikan; workflow sekarang memeriksa migrasi fresh PostgreSQL 16 dua kali, tetapi hasil run setelah perubahan ini tetap harus sukses diverifikasi. Tambahkan integration tests PostgreSQL dan buyer–supplier–admin E2E.
2. Audit migrasi dan schema pada database target; baseline migration hanya membuat tabel yang belum ada dan bukan retrofit kolom untuk database lama.
3. Provision Redis, private S3-compatible storage, ClamAV yang reachable, PostgreSQL, secrets, backup, retention, monitoring, dan alerting.
4. Uji deploy Render dari awal, migrasi, health check, upload/download, dan restore backup; dokumentasikan rollback.
5. Lakukan security review route-by-route, authorization negative tests antar-company, contact-filter adversarial tests, dan review legal/privacy/terms/support.
6. Otorisasi role kini diterapkan pada jalur utama pesan RFQ/order, klaim garansi, status order, dokumen, milestone, sengketa, dan fulfillment. Masih perlu audit menyeluruh setiap endpoint (termasuk seluruh akses baca), negative tests lintas perusahaan untuk setiap objek, serta uji role matrix pada PostgreSQL. Koordinasi operasional pasca-award tanpa mengekspos kontak langsung, OCR/QR/image moderation, dan SLA/operational support masih perlu dikerjakan. Multi-item RFQ, per-item supplier quotation, perbandingan subtotal, snapshot order, dan invoice itemized sudah tersedia. Lifecycle undangan RFQ supplier (decline, buyer withdrawal, expiry saat RFQ ditutup) juga tersedia dan tercatat di audit log.
7. Putuskan/payment partner legal-compliant sebelum mengklaim gateway, escrow, settlement, atau refund otomatis.

## Status CI dan deployment

GitHub Actions runs #496–#520, termasuk perubahan migrasi, fitur multi-user, dan pembatasan role tambahan, berakhir `failure` pada kedua matrix job. API job melaporkan `steps` kosong dan tidak menyediakan log yang dapat dibaca (unduhan log mengembalikan BlobNotFound), sehingga penyebab failure belum dapat diisolasi dan belum ada bukti migrasi PostgreSQL, compile, atau pytest benar-benar berjalan. Status tetap BLOCKED/UNVERIFIED dan bukan bukti test suite lulus atau gagal. Perbaikan yang sudah masuk membuat migrasi 0009 kompatibel dengan baseline `metadata.create_all()` dan idempotent saat backfill. Migrasi 0010 juga kini memeriksa keberadaan expression index sebelum membuatnya: baseline metadata sudah membuat index tersebut pada database fresh, sedangkan database lama tetap mendapatkannya bila belum ada. Workflow menguji fresh PostgreSQL 16 migration dua kali sebelum compile dan pytest. Regression test baru menguji jalur baseline metadata, jalur schema lama tanpa index, dan pemanggilan migration berulang. Fitur multi-user menambahkan migrasi 0011, undangan bertoken hash 3 hari, lifecycle revoke/accept/expire, role internal terpisah, serta pembatasan aksi procurement/finance/fulfillment. Regression tests untuk lifecycle undangan, role procurement/finance, re-invite setelah revoke, dan idempotensi migrasi telah ditambahkan; semuanya belum dapat dinyatakan lulus karena runner tidak menyediakan log/steps. Pemilik repository perlu memeriksa Actions runner/entitlement dan billing, lalu rerun workflow setelah runner benar-benar tersedia.

`render.yaml` adalah blueprint konfigurasi, bukan bukti layanan telah diprovisikan atau deploy sukses. Aplikasi belum boleh disebut production-ready sampai release blockers di atas diverifikasi.
