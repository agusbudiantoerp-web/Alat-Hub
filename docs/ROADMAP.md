# AlatHub — Status Implementasi dan Pekerjaan Tersisa

Pembaruan status: 27 November 2026. Dokumen ini mencatat fitur yang benar-benar sudah
ada di repository dan membedakannya dari pekerjaan yang belum selesai. Status ini
bukan pernyataan bahwa aplikasi telah lolos uji produksi.

## Fitur yang sudah diimplementasikan

- [x] Registrasi perusahaan buyer/supplier, login, hashing password, logout POST dengan CSRF, dan pemeriksaan peran.
- [x] Verifikasi perusahaan oleh admin; listing hanya tampil publik setelah perusahaan terverifikasi dan listing disetujui.
- [x] Admin dapat menolak perusahaan pending atau menangguhkan/memulihkan perusahaan, mewajibkan alasan, mencatat audit, dan memutus sesi aktif pengguna yang ditolak/ditangguhkan.
- [x] Admin dapat menolak listing yang menunggu review dengan alasan wajib dan audit trail; transisi moderasi membatasi verifikasi/publikasi hanya pada status yang tepat.
- [x] Listing alat berat, rental, dump truck, dan spare part dengan harga indikatif opsional, satuan harga, jumlah unit/stok, pencarian kata kunci/jenis/kategori/provinsi, serta kontrol supplier untuk menjeda dan mengajukan ulang listing.
- [x] Pembuatan RFQ buyer hanya setelah perusahaan terverifikasi; pencocokan supplier berdasarkan kategori listing, provinsi domisili, serta cakupan layanan tambahan. Feed supplier menyembunyikan RFQ dari perusahaan buyer yang belum terverifikasi.
- [x] Normalisasi cakupan supplier dan pendaftaran perusahaan terhadap 38 nama provinsi resmi Indonesia; input tidak dikenal ditolak.
- [x] Penawaran supplier dengan harga satuan, pajak, biaya mobilisasi/pengiriman, lead time, masa berlaku, revisi, dan keputusan buyer.
- [x] Penerimaan penawaran membuat order.
- [x] Detail order menampilkan rincian biaya, aktivitas audit, serta update tahapan pelaksanaan/serah terima yang dibatasi berdasarkan peran buyer/supplier, disaring dari kontak eksternal, diberi notifikasi, dan dicatat dalam audit.
- [x] Transisi status order dengan otorisasi buyer/supplier dan pencatatan audit.
- [x] Pesan RFQ dalam platform, pembatasan pihak yang dapat berkomunikasi, dan penyaringan teks kontak/tautan termasuk normalisasi Unicode, format email bertanda [at]/[dot], domain eksternal tanpa skema URL, serta domain short-link umum.
- [x] Notifikasi dalam aplikasi yang dibatasi per penerima.
- [x] Pengajuan sengketa oleh buyer/supplier dan tindak lanjut admin.
- [x] Halaman audit trail khusus admin dengan filter jenis aktivitas dan tampilan maksimal 200 aktivitas terbaru.
- [x] Ekspor audit CSV khusus admin dengan filter event/rentang tanggal UTC, batas 10.000 baris, proteksi formula spreadsheet, dan respons no-store.
- [x] Dashboard ringkasan operasional admin: antrean verifikasi/listing, RFQ, order aktif/selesai, konversi penawaran, pembayaran menunggu review, serta sengketa tertua; akses admin-only tanpa menambah skema database.
- [x] Antrean sengketa admin terpisah dengan filter status/umur, urutan kasus tertua, label prioritas 24/72 jam, batas hasil, dan pembaruan status/audit yang sudah ada; ambang ini indikator internal, bukan SLA kontraktual.
- [x] Dashboard kinerja supplier per perusahaan: jumlah penawaran, penerimaan/penolakan, rasio penerimaan, order selesai/aktif, dan sengketa; angka berbasis transaksi AlatHub, tanpa rating buatan, dengan pengujian isolasi data antar-supplier.
- [x] Rate limit dasar, CSRF, header keamanan, pemeriksaan koneksi database pada /health, serta kewajiban SECRET_KEY di production.
- [x] Perintah CLI untuk inisialisasi database dan pembuatan admin pertama.
- [x] Workflow GitHub Actions untuk compile dan pytest; eksekusi CI masih belum berhasil mendapatkan runner.
- [x] Blueprint deployment Render tersedia, tetapi belum diprovisikan atau diuji smoke test.

## Prioritas pengembangan berikutnya

Dashboard kinerja supplier berbasis transaksi telah ditambahkan; metrik bukan jaminan kualitas dan tidak digunakan untuk mengarang skor reputasi. Pengujian regresi/isolasi data telah ditulis, menunggu eksekusi test suite yang dapat diverifikasi.


1. **Migrasi database:** Flask-Migrate/Alembic dan baseline untuk database baru sudah ditambahkan. Audit skema database lama dan buat migrasi perubahan kolom secara eksplisit sebelum mengaktifkan migrasi pada database yang sudah berisi data.
2. **Uji kualitas:** jalankan seluruh test suite secara lokal/CI, tambah pengujian PostgreSQL, otorisasi negatif lintas perusahaan, dan alur end-to-end buyer–supplier–admin. Pengujian baru untuk ranking penawaran, tanggal kebutuhan, dan variasi kontak sudah ditambahkan tetapi belum dapat dijalankan oleh runner CI.
3. **Anti-circumvention:** perluas uji bypass terhadap teks tersamarkan dan domain eksternal; bangun moderasi serta pencatatan percobaan yang tidak menyimpan string kontak mentah. Deteksi domain mandiri kini ditambahkan, tetapi QR/OCR, ejaan nomor dengan kata, dan kanal komunikasi visual masih belum ditangani. Penyaringan teks bukan jaminan transaksi tidak berpindah ke luar platform.
4. **Dokumen dan bukti transaksi:** implementasikan penyimpanan privat, batas ukuran/jenis file, pemeriksaan konten, akses berdasarkan peserta order, serta OCR sebelum menerima lampiran.
5. **RFQ dan katalog:** multi-line RFQ, spesifikasi spare part/kompatibilitas, filter/pencarian/paginasi, undangan supplier, dan perbandingan penawaran.
6. **Operasional order:** pemindaian malware untuk lampiran bukti order (adapter S3-compatible privat sudah tersedia; kredensial bucket produksi dan pemindaian malware masih perlu dikonfigurasi), SLA formal, pembatalan yang lebih lengkap, riwayat status yang mudah diaudit, dan proses komplain. Antrean sengketa dengan indikator umur 24/72 jam sudah tersedia sebagai monitoring internal, belum menjadi SLA otomatis.
7. **Admin:** antrean moderasi, pencarian audit lanjutan, laporan operasional, dan penolakan perusahaan saat registrasi; dashboard KPI operasional dasar sudah tersedia.
8. **Komersial:** paket langganan supplier, aturan komisi transparan, invoice dan status pembayaran. Payment gateway, escrow, dan payout tidak boleh diklaim tersedia sebelum integrasi dan review hukum/operasional selesai.
9. **Production readiness:** PostgreSQL, backup/restore, penyimpanan rate-limit bersama untuk multi-worker, monitoring, kebijakan privasi/syarat layanan, uji beban, security review, deployment dan rollback.

## Status pengujian dan deployment

Workflow CI telah terpicu oleh push, tetapi GitHub Actions menyelesaikan job dengan
`runner_id: 0` dan tanpa langkah eksekusi. Ini menunjukkan runner tidak dialokasikan;
bukan bukti bahwa test gagal karena kode, tetapi juga bukan bukti test lulus. Tidak ada
hasil pytest/compile yang terverifikasi dari run tersebut.

File `render.yaml` adalah konfigurasi blueprint saja. Belum ada bukti bahwa layanan
Render dan PostgreSQL telah dibuat, dikonfigurasi dengan kredensial, atau lolos
deployment smoke test.

## Release gate

AlatHub belum boleh disebut production-ready sampai migrasi database, pengujian
keamanan dan alur bisnis, backup/restore, deployment smoke test, serta prosedur
operasional dan legal selesai diverifikasi.


## Invoice dan pembayaran
- [x] Proforma invoice otomatis dengan snapshot harga/kuantitas/pajak/mobilisasi dan akses peserta order.
- [x] Pengajuan referensi transfer manual oleh buyer, status pending, verifikasi admin, audit trail, notifikasi.
- [x] Pemeriksaan nominal pembayaran terhadap proforma, pencegahan pembayaran terverifikasi ganda, akses privat bukti transfer pada antrean admin, dan gerbang pembayaran sebelum pelaksanaan/penyelesaian order.
- [ ] Integrasi payment gateway berizin (virtual account/QRIS) dan webhook idempotent.
- [ ] Escrow/penahanan dana, settlement supplier, refund, dan rekonsiliasi setelah kajian legal, komersial, dan kemitraan penyedia pembayaran.
- [ ] Faktur pajak resmi melalui integrasi penyedia/otoritas yang sesuai; proforma saat ini bukan faktur pajak.

- [x] Adapter object storage privat S3-compatible, akses melalui aplikasi, dan penyimpanan lokal untuk development.
- [ ] Konfigurasi bucket privat production, kebijakan retensi/backup, dan antivirus scanning sebelum go-live.

- [x] Percakapan order buyer-supplier di dalam platform, pembatasan kontak eksternal, rate limit, audit trail, dan notifikasi.
- [ ] Moderasi lampiran visual (OCR/QR) dan deteksi pola penyamaran kontak lanjutan.

- [x] Tarif komisi supplier yang dapat dikonfigurasi admin, snapshot per order, ledger jatuh tempo setelah order selesai, pembebasan dengan alasan, dan audit trail.
- [x] Tampilan tagihan komisi supplier yang dapat dicetak, memuat dasar/tarif snapshot dan status, dengan akses terbatas pada supplier terkait/admin.
- [ ] Rekonsiliasi otomatis dan settlement melalui penyedia pembayaran; tagihan saat ini merupakan dokumen internal, bukan faktur pajak.

- [x] Pencatatan penerimaan komisi supplier secara manual dengan referensi transfer, pencegahan pencatatan ganda, dan audit trail.
- [x] Laporan operasional CSV khusus admin untuk order, pembayaran, komisi, dan sengketa dengan filter tanggal UTC dan perlindungan formula spreadsheet.

- [x] Profil supplier publik untuk perusahaan terverifikasi: lokasi dan area layanan, katalog aktif, jumlah order selesai; tidak menampilkan kontak langsung dan menyaring listing non-publik.


## Buyer quote comparison (implemented)
- Buyer RFQ detail now includes a side-by-side comparison of supplier verification status, unit price, tax, delivery/mobilization, estimated total, lead time, validity date, and quote status.
- Estimated totals use the same calculation as quote ranking and proforma order pricing: unit price × RFQ quantity + tax + delivery/mobilization.
- Supplier names link to verified public company profiles. Profiles do not expose direct phone/email; buyer clarification remains in AlatHub messaging.
- Verification status is shown explicitly so a pending supplier is not mistaken for a verified company.
- Automated regression coverage added for comparison values, profile links, pending verification labels, and contact privacy.


## Quote validity safeguards (implemented)
- Buyer RFQ comparison and quote cards visibly label submitted/revised offers past their validity date as expired.
- Expired offers no longer show accept, decline, or revision-request actions in the buyer interface.
- Server-side decision endpoints reject expired offers with HTTP 409, including direct POST attempts, so hiding buttons is not the only safeguard.
- Regression coverage verifies expired offers cannot create an order or change RFQ/quote status.


## Renewal penawaran kedaluwarsa (implemented)
- [x] Supplier dapat memperbarui penawaran yang kedaluwarsa selama RFQ masih terbuka, tanpa harus menunggu buyer meminta revisi.
- [x] Pembaruan harga, pajak, mobilisasi, lead time, dan masa berlaku menaikkan nomor revisi serta menghasilkan audit event `QUOTE_RENEWED`.
- [x] Penawaran kedaluwarsa tetap tidak dapat diterima/ditolak/diminta revisi buyer; RFQ tidak berubah status dan tidak membuat order hanya karena supplier memperbarui penawaran.
- [x] Regression test mencakup akses form, pembaruan, audit event, dan status RFQ/order.


## Gerbang penyelesaian order dan sengketa (implemented)
- [x] Mencegah status order menjadi completed selama terdapat sengketa order berstatus open atau under_review.
- [x] Pemeriksaan dilakukan di server untuk buyer dan admin; tidak bergantung pada tombol UI.
- [x] Penyelesaian sengketa harus tercatat sebagai resolved atau rejected beserta catatan admin sebelum order dapat diselesaikan.
- [x] Regression test mencakup sengketa open, under_review, dan penyelesaian setelah sengketa ditutup.


## Referensi pembayaran lintas order (implemented)
- [x] Menolak referensi transfer yang sudah pernah dipakai pada pengajuan pembayaran lain setelah normalisasi spasi dan kapitalisasi.
- [x] Memeriksa ulang referensi sebelum admin mengesahkan pembayaran untuk mencegah satu referensi bank disahkan pada dua order.
- [x] Regression test untuk referensi yang sama dengan variasi huruf besar/kecil dan spasi.


## Gerbang pembayaran order (implemented)
- [x] Admin tidak dapat melewati verifikasi pembayaran untuk memulai atau menyelesaikan order.
- [x] Regression test memastikan transisi `in_progress` dan `completed` ditolak bila tidak ada pembayaran terverifikasi.


## Pengamanan pembatalan order setelah pengajuan pembayaran (implemented)
- [x] Mencegah buyer, supplier, dan admin membatalkan order ketika pembayaran masih submitted atau sudah verified.
- [x] Pembayaran submitted harus ditolak admin terlebih dahulu sebelum pembatalan order diizinkan.
- [x] Pembayaran verified tidak dapat dihapus jejaknya melalui pembatalan order; kasus harus melalui sengketa dan penyelesaian/refund yang tercatat.
- [x] Regression test mencakup pembayaran pending, verified, serta pembatalan setelah pembayaran ditolak.
- [ ] Workflow refund manual terstruktur dan bukti pengembalian dana; refund otomatis/payment gateway belum tersedia.


## Refund manual pembayaran (implemented)
- [x] Model refund terpisah mempertahankan riwayat pembayaran awal dan mencatat admin, nominal, referensi bank unik, catatan, dan waktu.
- [x] Endpoint admin-only hanya menerima refund atas pembayaran verified; mendukung refund sebagian.
- [x] Batas kumulatif refund tidak boleh melampaui nominal pembayaran; referensi refund tidak boleh digunakan ulang.
- [x] Audit trail dan notifikasi buyer/supplier untuk setiap refund tercatat.
- [x] Migrasi Alembic khusus membuat tabel refund dan indeks referensi unik.
- [ ] Payment gateway, instruksi transfer otomatis, verifikasi mutasi bank, dan refund otomatis tetap belum tersedia.


- [x] Order diblokir dari pelaksanaan/penyelesaian setelah refund mulai dicatat sampai admin menyelesaikan penanganan.
- [x] Pembatalan order dengan pembayaran verified hanya diizinkan setelah refund penuh seluruh pembayaran verified tercatat; pembayaran asli tetap utuh dalam audit.
- [x] Riwayat refund ditampilkan kepada buyer dan supplier pada detail order.
- [x] Endpoint server membekukan milestone pelaksanaan/serah terima setelah refund mulai dicatat; form milestone disembunyikan pada detail order.
- [x] Regression test memastikan buyer tidak dapat menambahkan milestone penerimaan setelah refund sebagian dicatat.


## Pengamanan konfigurasi production (implemented)
- [x] Aplikasi menolak startup production jika rate-limit masih memakai `memory://`; gunakan Redis bersama melalui `RATELIMIT_STORAGE_URI`.
- [x] Aplikasi menolak startup production jika bucket object storage privat dan credential belum lengkap; bukti order tidak boleh bergantung pada disk ephemeral.
- [x] Render blueprint meminta URL Redis dan credential object storage sebagai environment variable yang harus diisi pemilik deployment.
- [x] Regression test memeriksa kedua kondisi startup yang tidak aman.
- [ ] Pemilik deployment tetap harus membuat Redis dan bucket privat, memasukkan credential, menguji backup/restore, dan menjalankan acceptance test pada PostgreSQL/hosting aktual.


## Keamanan dokumen order (implemented)
- [x] Validasi magic signature PDF/JPG/PNG dan batas ukuran unggahan.
- [x] Pemindaian malware ClamAV INSTREAM sebelum file disimpan; scanner tidak tersedia/respons tidak valid menyebabkan unggahan ditolak.
- [x] Production startup mewajibkan CLAMAV_HOST; konfigurasi port dan timeout tersedia di Render dan .env.example.
- [x] Penolakan file terdeteksi malware dicatat di audit tanpa menyimpan isi file.
- [x] Nama objek penyimpanan harus berupa kunci acak 48 karakter hex dengan ekstensi yang diizinkan; path traversal ditolak.
- [x] Regression tests untuk file bersih, malware, scanner down, scanner wajib di production, dan path traversal.
- [ ] OCR/QR dan pemeriksaan kontak yang tertanam dalam gambar/PDF masih memerlukan integrasi terpisah.
