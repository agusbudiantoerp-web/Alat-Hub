# AlatHub — Acceptance Test Plan

Pengujian penerimaan dilakukan satu putaran setelah implementasi dinyatakan lengkap.

## A. Akun dan akses
- [ ] Registrasi buyer dan supplier.
- [ ] Login/logout dan proteksi CSRF pada seluruh aksi POST.
- [ ] Buyer tidak dapat membuka fungsi supplier/admin.
- [ ] Buyer dan supplier dapat memperbarui nomor kontak melalui profil.
- [ ] Supplier tidak dapat membuka fungsi buyer/admin.
- [ ] Akun nonaktif tidak dapat login.
- [ ] Admin wajib mengisi alasan minimal 10 karakter saat menonaktifkan atau mengaktifkan kembali akun.
- [ ] Perubahan status akun mencatat aktor, alasan, waktu, dan notifikasi; perubahan bersamaan tidak boleh menimpa keputusan admin lain.
- [ ] Admin dapat melihat riwayat perubahan status akun beserta alasan pada dashboard.
- [ ] Percobaan login berulang dibatasi per IP client melalui reverse proxy.

## B. Marketplace
- [ ] Listing baru berstatus pending dan tidak terlihat publik.
- [ ] Supplier dapat mengedit listing miliknya; perubahan kembali ke pending dan supplier lain tidak dapat mengeditnya.
- [ ] Admin menyetujui listing; penolakan dan penonaktifan wajib menyertakan alasan yang tampil pada dashboard, audit log, dan notifikasi supplier.
- [ ] Moderasi listing dan laporan menolak keputusan admin yang sudah kedaluwarsa akibat perubahan status oleh admin lain.
- [ ] Hanya listing approved tampil di marketplace dan halaman detail.
- [ ] Filter jenis alat berat dan spare part bekerja.
- [ ] Filter jual/sewa bekerja; spare part hanya dapat dijual.
- [ ] Supplier hanya menerima RFQ yang cocok pada jenis barang, kategori, dan tipe transaksi.
- [ ] Pencarian kata kunci dan lokasi, filter rentang harga, pengurutan harga, serta pagination bekerja.
- [ ] Detail alat menampilkan spesifikasi; detail spare part menampilkan part number/stok/garansi.
- [ ] Listing spare part menolak part number, kondisi, stok bulat, atau ketentuan garansi yang kosong; stok nol hanya boleh menggunakan status by request.
- [ ] Foto listing JPG/PNG/WEBP tervalidasi, dibatasi ukuran/resolusi, dan tidak dapat diakses publik sebelum listing disetujui.

## C. RFQ dan quotation
- [ ] Buyer membuat RFQ untuk alat berat dan spare part.
- [ ] RFQ hanya ditampilkan kepada supplier yang memiliki listing approved dengan jenis yang sesuai.
- [ ] Supplier mengirim satu quotation per RFQ; submit/revisi bersamaan tidak boleh membuat duplikat atau mengubah quotation setelah buyer memutuskan.
- [ ] Harga, satuan, lead time, dan tanggal berlaku tampil sebagai field berbeda.
- [ ] Supplier wajib menjelaskan pengiriman/mobilisasi, garansi, retur/pengembalian, dan pengecualian; opsi 'tidak berlaku' harus dinyatakan secara eksplisit.
- [ ] Buyer menerima atau menolak quotation.
- [ ] Saat quotation diterima, RFQ berubah menjadi awarded dan quotation lain ditolak.
- [ ] Quotation kedaluwarsa tidak dapat diterima atau dihidupkan kembali melalui revisi supplier.
- [ ] Snapshot order dan komisi harus memakai nilai quotation yang benar-benar terkunci saat acceptance; supplier tidak dapat merevisi setelah diterima.
- [ ] Quotation yang diterima otomatis membuat order.
- [ ] Nomor kontak pemasok baru terlihat oleh buyer setelah quotation diterima.

## D. Order
- [ ] Supplier mengonfirmasi atau menolak order.
- [ ] Jika supplier menolak, RFQ terbuka kembali dan buyer dapat memilih quotation alternatif.
- [ ] Supplier mengubah status menjadi in progress dan completed.
- [ ] Buyer dapat membatalkan order sebelum pekerjaan dimulai.
- [ ] Setiap perubahan status memiliki order event.
- [ ] Notifikasi RFQ, quotation, order, dan moderasi listing diterima oleh pengguna yang tepat.
- [ ] Pengguna hanya dapat menandai notifikasinya sendiri sebagai dibaca.
- [ ] Nomor kontak buyer baru terlihat oleh supplier setelah order terbentuk.

## E. Admin dan audit
- [ ] Admin melihat listing, RFQ, quotation, dan pengguna.
- [ ] Admin dapat menonaktifkan/mengaktifkan akun buyer/supplier.
- [ ] Supplier mengunggah dokumen NIB/NPWP/akta dengan tipe dan ukuran tervalidasi.
- [ ] Dokumen perusahaan hanya dapat diunduh oleh pemilik akun atau admin.
- [ ] Admin menyetujui/menolak dokumen dengan catatan; status dan notifikasi supplier diperbarui.
- [ ] Halaman supplier dan admin menjelaskan bahwa persetujuan dokumen adalah review internal, bukan verifikasi eksternal atau jaminan legalitas.
- [ ] Aksi penting tercatat pada audit_logs.

## F. Operasional
- [ ] Database persisten setelah restart.
- [ ] Backup database berhasil dibuat; restore hanya berjalan dengan konfirmasi, memulihkan data, dan menyimpan snapshot sebelum restore.
- [ ] SECRET_KEY production wajib diset melalui environment.
- [ ] Demo seed tidak dijalankan di production.
- [ ] GitHub Actions menjalankan pytest dan menghasilkan laporan JUnit untuk suite SQLite serta PostgreSQL opt-in.
- [ ] robots.txt dan sitemap.xml dapat diakses; sitemap hanya memuat halaman publik dan listing approved.
- [ ] Deploy staging dan smoke test URL publik sebelum peluncuran.

Catatan: escrow, pembayaran, chat real-time, verifikasi perusahaan eksternal, notifikasi email/WhatsApp, serta integrasi logistik bukan bagian dari MVP tahap ini.

## I. Paket supplier dan entitlement
- [ ] Admin dapat menetapkan Starter/Growth/Enterprise, perubahan tercatat di audit log dan notifikasi.
- [ ] Starter membatasi pembuatan listing pada 10; Growth 50; Enterprise tidak dibatasi.
- [x] Regression test ditambahkan untuk supplier yang melebihi cap setelah downgrade: listing lama tetap dapat dikelola, sedangkan listing baru diblokir. (Eksekusi CI masih menunggu runner.)
- [ ] Tidak ada billing/pembayaran otomatis; status paket harus dijelaskan sebagai penetapan admin manual.


## RC19 — bukti transaksi privat
- [ ] Buyer aktif dengan izin receive_goods dapat mengunggah foto JPG/PNG/WEBP ke record pengiriman milik order perusahaannya.
- [ ] Supplier aktif dengan izin manage_delivery dapat mengunggah foto bukti pengiriman pada order yang sama.
- [ ] Anggota organisasi lawan dapat melihat dan mengunduh bukti; akun dari organisasi lain menerima 404.
- [ ] Akun yang tidak memiliki izin transaksi tidak dapat mengunggah meskipun mengetahui order ID dan attachment ID.
- [ ] File PDF, SVG, HTML, file palsu dengan ekstensi gambar, gambar rusak, dan file lebih dari 5 MB ditolak.
- [ ] Foto yang diterima diproses ulang; metadata EXIF/GPS tidak ikut disimpan dan filename fisik berupa UUID acak.
- [ ] Unduhan memakai private/no-store, nosniff, dan Content-Security-Policy sandbox.
- [ ] Bukti dapat dikaitkan ke delivery, warranty claim, dan invoice dengan pemeriksaan izin masing-masing.
- [ ] Batas 30 foto per order dan 15 foto per anggota per 24 jam diterapkan secara konsisten.
- [ ] Admin dapat melihat/unduh bukti secara read-only; admin tidak dapat mengunggah sebagai pihak transaksi.
- [ ] audit-media mendeteksi file bukti yang hilang/yatim tanpa menghapus file di luar pola nama buatan aplikasi.
- [ ] Uji lintas organisasi, role, PostgreSQL migration, dan alur upload/download dijalankan pada fase acceptance menyeluruh.


## RC20 — banding moderasi kontak
- [ ] Pengguna hanya dapat melihat event moderasi miliknya sendiri.
- [ ] Pengguna dapat mengajukan satu banding untuk setiap event miliknya; event milik pengguna lain menghasilkan 404.
- [ ] Penjelasan kurang dari 30 atau lebih dari 1.500 karakter ditolak.
- [ ] Penjelasan berisi pola kontak/tautan ditolak dan tidak disimpan.
- [ ] Duplikasi banding untuk event yang sama ditolak, termasuk dua submit bersamaan (unique constraint + conflict-safe insert).
- [ ] Admin dapat menerima/menolak banding pending dengan alasan minimal 20 karakter.
- [ ] Keputusan bersifat conditional; dua keputusan bersamaan tidak boleh menimpa keputusan pertama.
- [ ] Event banding append-only dan pengguna menerima notifikasi hasil.
- [ ] Banding diterima tidak mengubah filter global dan tidak memulihkan teks asli yang tidak pernah disimpan.
- [ ] Uji false positive, false negative, akses lintas akun, dan notifikasi dijalankan pada acceptance menyeluruh.


## RC21 — email undangan organisasi
- [ ] Tanpa SMTP, undangan tetap dibuat dan tautan satu kali ditampilkan; tidak ada kegagalan request.
- [ ] Dengan SMTP STARTTLS, koneksi melakukan EHLO, STARTTLS, autentikasi, lalu mengirim email.
- [ ] Dengan SMTP SSL, koneksi memakai TLS implisit.
- [ ] SMTP plaintext dan konfigurasi tidak valid ditolak.
- [ ] Tautan undangan HTTP tidak dikirim lewat email; hanya HTTPS yang boleh dikirim.
- [ ] PUBLIC_BASE_URL yang diset harus menjadi host kanonis pada tautan undangan email.
- [ ] Alamat email dan header injection CR/LF ditolak sebelum koneksi SMTP.
- [ ] Token undangan tetap disimpan hanya dalam bentuk hash; token mentah tidak ditulis ke log/database.
- [ ] Kegagalan SMTP tidak membatalkan undangan yang telah dibuat dan fallback link tetap tersedia.
- [ ] Pengiriman sandbox diverifikasi dengan mailbox provider sebelum aktivasi produksi.


## RC22 — importer PostgreSQL parity
- [ ] SQLite importer menerima tepat 43 tabel aplikasi dan menolak tabel yang hilang/tidak dikenal.
- [ ] Urutan pembuatan tabel memenuhi seluruh foreign-key dependencies dari app.py dan dua schema modules.
- [ ] Semua 23 append-only trigger names, tabel, operasi, dan error messages cocok dengan SQLite source.
- [ ] Semua 38 explicit index names ada dalam PostgreSQL migration set.
- [ ] Importer menyalin seluruh tabel dalam batch, memverifikasi row count dan checksum, serta menyelaraskan identity sequences.
- [ ] Live PostgreSQL importer test menghasilkan 44 base tables termasuk migration ledger dan 23 user-defined triggers.
- [ ] Runtime migration history seeding mencapai versi 25; second initialization tidak mengulang migrasi.
