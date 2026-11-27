# AlatHub — B2B Heavy Equipment & Spare Parts Marketplace

AlatHub adalah marketplace B2B nasional Indonesia untuk alat berat dan spare part. MVP menyediakan listing alat berat untuk jual/sewa dan spare part untuk dijual dengan foto, moderasi admin, pencarian, filter lokasi dan rentang harga, pengurutan, serta sitemap listing publik, RFQ buyer, quotation supplier dengan masa berlaku dan revisi, keputusan buyer, notifikasi in-app, serta order lifecycle tanpa escrow. Buyer dan supplier dapat mendaftarkan nomor kontak privat untuk kebutuhan administrasi; nomor tersebut tidak ditampilkan otomatis kepada lawan transaksi. Diskusi komersial diarahkan ke percakapan internal yang terikat pada RFQ/order, dengan moderasi awal untuk nomor telepon, email, akun sosial, dan tautan kontak.

## Status
Branch `development` berisi implementasi MVP awal. Belum dinyatakan production-ready dan belum di-deploy. Pengujian penerimaan menyeluruh dilakukan setelah seluruh pengembangan selesai.

## Stack
- Python 3.12+
- Flask
- SQLite (MVP awal)
- Gunicorn / Render
- GitHub Actions + pytest

## Menjalankan di Windows
1. Install Python 3.12+.
2. Jalankan `run_windows.bat`.
3. Buka `http://127.0.0.1:5000`.
4. Database disimpan pada `instance/alathub.sqlite3`.
5. Untuk data contoh lokal saja, jalankan `flask --app app seed-demo` dari folder project. Perintah ini membuat akun demo dan satu listing; jangan jalankan di production.

## Menjalankan tes otomatis
Untuk pengembangan, install `requirements-dev.txt`, lalu jalankan `pytest -q`. GitHub Actions menjalankan rangkaian tes yang sama pada setiap push dan pull request.

## Draft invoice komisi

Admin dapat membuka Dashboard → Invoice komisi (`/admin/commission/invoices`) untuk membuat satu draft invoice dari akrual komisi yang sudah disetujui. Sistem menyimpan dasar nilai, tarif, nominal, order, dan catatan pemeriksaan sebagai snapshot serta mencegah satu akrual ditagihkan melalui lebih dari satu invoice. Draft muncul pada administrasi invoice umum dan dapat ditinjau sebelum penerbitan.

Draft bukan invoice yang telah diterbitkan, bukan Faktur Pajak, dan belum menjadi tagihan jatuh tempo. Pemeriksaan dasar pengenaan, pajak, identitas perpajakan, perjanjian supplier, serta rekonsiliasi pembayaran tetap diperlukan sebelum komersialisasi.

## Akrual komisi setelah order selesai

Ketika supplier menandai order sebagai selesai, AlatHub membuat catatan akrual komisi indikatif berdasarkan snapshot harga quotation dan tarif komisi yang berlaku saat buyer menerima quotation. Akrual masuk ke Dashboard → Akrual komisi untuk diperiksa admin. Admin wajib memberikan catatan sebelum menyetujui atau membatalkannya. Supplier mendapat notifikasi jika akrual disetujui.

Persetujuan akrual bukan invoice, bukan bukti penerimaan uang, dan belum memotong saldo supplier. Penerbitan invoice, pajak, penyesuaian pembatalan, credit note, serta settlement masih memerlukan implementasi dan rekonsiliasi tersendiri. Basis harga quotation harus diperiksa terhadap kontrak dan satuan komersial sebelum penagihan.

## Kebijakan komisi marketplace

Admin dapat membuka Dashboard → Komisi (/admin/commission) untuk mencatat kebijakan komisi versi baru. Tarif dibatasi 0–10%, dua angka desimal, dengan alasan perubahan wajib. Kebijakan memiliki waktu efektif dan audit trail. Saat buyer menerima quotation, sistem menyimpan snapshot tarif dan harga quotation pada order. Kebijakan default adalah 0% sampai admin menetapkan tarif.

**Batasan penting:** modul saat ini mencatat kebijakan, snapshot order, akrual indikatif, pemeriksaan admin, dan pembuatan draft invoice internal dari akrual yang disetujui. Draft belum menjadi tagihan resmi dan tidak otomatis menagih supplier. Dasar komisi (nilai bruto/neto, komponen yang dikecualikan, pajak, pembatalan, serta perjanjian supplier) wajib disetujui secara bisnis dan legal sebelum penagihan komersial diaktifkan.

## Backup dan restore database SQLite
- Backup konsisten tanpa menghentikan aplikasi: `flask --app app backup-db`.
- Periksa versi skema dan integritas: `flask --app app db-status`.
- Backup ke lokasi tertentu: `flask --app app backup-db --output C:\\AlatHubBackups\\alathub.sqlite3`.
- Restore memerlukan konfirmasi eksplisit: `flask --app app restore-db C:\\AlatHubBackups\\alathub.sqlite3 --confirm`.
- Sebelum restore, aplikasi otomatis membuat snapshot database aktif dengan akhiran `.pre-restore-<timestamp>.sqlite3`. Simpan backup di lokasi terpisah dari server untuk pemulihan bencana; perintah ini belum mengirim backup ke cloud.

**Database compatibility:** SQLite remains the default runtime. The `development` branch also contains an explicitly opt-in PostgreSQL runtime (`DATABASE_BACKEND=postgresql`) with a compatibility facade and versioned schema initialization. PostgreSQL is intended for controlled CI/staging validation only: full route parity, successful executable CI, concurrency/rollback acceptance, and backup/restore rehearsal are still release gates. Do not switch production to PostgreSQL or merge to `main` based on source presence alone. See [docs/POSTGRESQL_RUNTIME_ADAPTER.md](docs/POSTGRESQL_RUNTIME_ADAPTER.md), [docs/POSTGRESQL_MIGRATION.md](docs/POSTGRESQL_MIGRATION.md), and [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md).

## Persiapan migrasi PostgreSQL

Panduan migrasi dan rollback tersedia di [docs/POSTGRESQL_MIGRATION.md](docs/POSTGRESQL_MIGRATION.md). Utilitas migrasi satu kali ada di `scripts/migrate_sqlite_to_postgres.py`; mode default hanya dry-run dan `--apply` mensyaratkan target schema kosong.

**Penting:** aplikasi Flask saat ini masih berjalan dengan SQLite. Utilitas ini hanya memindahkan struktur dan data; belum mengubah runtime Flask menjadi kompatibel dengan PostgreSQL. Jangan lakukan cutover atau mengarahkan aplikasi ke URL PostgreSQL sebelum adapter runtime, migrasi, dan acceptance test PostgreSQL selesai. File upload perlu dipindahkan dan diverifikasi secara terpisah.

## Membuat admin
Setelah environment aktif, jalankan `flask --app app create-admin` dan ikuti prompt. Buat admin dengan password kuat. Jangan menggunakan akun demo pada production.

## Environment variables
- `SECRET_KEY`: wajib rahasia acak di production.
- `DATABASE_PATH`: default `instance/alathub.sqlite3`.
- `UPLOAD_FOLDER`: default `instance/uploads`; pada Render tersimpan di `/var/data/uploads` pada persistent disk.
- `PUBLIC_BASE_URL`: domain kanonis publik untuk robots.txt dan sitemap.xml; isi setelah domain staging/production tersedia.
- `COOKIE_SECURE`: set `1` jika HTTPS aktif.
- `FLASK_DEBUG`: aktifkan hanya untuk development lokal.

## Dokumentasi
- `docs/ARCHITECTURE.md` — arsitektur dan batasan.
- `docs/COMPANY_ACCOUNTS_RC10.md` — status company account, undangan tim, dan batasan akses organisasi.
- `docs/ANTI_DISINTERMEDIATION_POLICY.md` — persyaratan wajib untuk meminimalkan transaksi buyer-supplier di luar AlatHub.
- `docs/BASELINE_REVIEW.md` — review baseline awal.
- `docs/ROADMAP.md` — roadmap pengembangan.
- `docs/DEPLOYMENT.md` — panduan deployment.
- `docs/ACCEPTANCE_TEST.md` — daftar pengujian penerimaan.
- `docs/DATA_DICTIONARY.md` — tabel dan status data.
- `docs/SECURITY.md` — kontrol keamanan dan pekerjaan yang masih diperlukan.

## Alur order
Order dibuat otomatis setelah buyer menerima quotation. Supplier dapat mengonfirmasi, menolak, memulai, dan menyelesaikan pekerjaan. Jika supplier menolak order, RFQ dibuka kembali agar buyer dapat memilih penawaran alternatif.

## Kebijakan platform
Halaman Tentang, FAQ, Syarat dan Ketentuan, serta Kebijakan Privasi tersedia pada aplikasi. Dokumen Syarat dan Ketentuan serta Kebijakan Privasi masih berupa rancangan awal dan wajib ditinjau penasihat hukum sebelum peluncuran publik.

Supplier dapat mengirim dokumen NIB/NPWP/akta (PDF/JPG/PNG maksimal 5 MB) melalui halaman pemeriksaan dokumen. Dokumen privat hanya dapat diakses pemilik akun dan admin; admin dapat menyetujui atau menolak dengan alasan. Status disetujui hanya berarti dokumen telah ditinjau secara internal oleh AlatHub, bukan verifikasi ke instansi pemerintah atau jaminan keabsahan dokumen.

## Paket supplier (administrasi manual)
- Paket default Starter: maksimum 10 listing per supplier.
- Growth: maksimum 50 listing.
- Enterprise: tanpa batas listing.
- Admin menetapkan paket secara manual dari dashboard dengan alasan minimal 10 karakter; perubahan tercatat di audit log dan menghasilkan notifikasi supplier. Perubahan berlaku langsung untuk batas pembuatan listing berikutnya; listing lama tidak otomatis dihapus atau dinonaktifkan saat downgrade.
- Tidak ada billing, langganan otomatis, pembayaran, invoice, atau komisi yang dieksekusi. Paket ini hanya kontrol entitlement internal untuk pengujian dan perencanaan komersial.

## Fitur yang belum termasuk MVP
Escrow/pembayaran, chat real-time/push, lampiran percakapan, pemindaian konten/file lanjutan, verifikasi eksternal perusahaan, notifikasi email/WhatsApp, dan integrasi logistik.


## Next implementation work
See [`docs/NEXT_IMPLEMENTATION.md`](docs/NEXT_IMPLEMENTATION.md) for the consolidated engineering sequence and release gate. This is a work plan, not a claim that these items have been implemented or accepted.

## Architecture and production data services

The production database and file-storage decisions, required adapter work, migration gates, and release blockers are documented in [docs/ADR_PRODUCTION_DATA_SERVICES.md](docs/ADR_PRODUCTION_DATA_SERVICES.md). SQLite remains the default runtime and filesystem uploads remain the current storage implementation. The `development` branch includes an opt-in PostgreSQL runtime and SQLite importer, but full CI acceptance, route parity, concurrency, backup/restore, and production cutover are still pending. Shared object storage is not implemented.

## Commercial model specification

The business rules and remaining legal/finance decisions are specified in [docs/COMMERCIAL_MODEL.md](docs/COMMERCIAL_MODEL.md). The current SQLite runtime contains an internal billing workflow: admin draft invoice creation and issuance, manual payment ledger entries, full payment reversals, and commission policy/accrual review with draft commission invoice creation. These records are not payment-provider confirmations, tax invoices, bank settlement, or proof of funds received. See the release gate for test and production limitations.

## CI diagnostics

The GitHub Actions workflow preserves a diagnostics artifact on every run, including dependency versions, Python version, repository file listing, and pytest collection output. The test step uses verbose pytest output and a JUnit report. If GitHub's job-log API is unavailable, download the `pytest-diagnostics` artifact from the workflow run to diagnose runner failures. This change improves observability; it does not imply that tests currently pass.

## Release gate

Before any production launch, follow the evidence-based checklist in [docs/RELEASE_GATE.md](docs/RELEASE_GATE.md). The current branch is development and is not certified production-ready.


## Percakapan internal dan perlindungan kontak (fondasi)
Buyer dan supplier yang memiliki quotation pada RFQ, atau menjadi pihak pada order, dapat berkomunikasi melalui menu Pesan. Setiap thread dibatasi pada pasangan buyer-supplier dan konteks RFQ/order. Pesan menyimpan pengirim, isi, dan waktu; pesan tidak dapat dibaca oleh akun yang bukan pihak transaksi. Moderasi awal menolak pola nomor telepon Indonesia, email, akun sosial, dan tautan kontak eksternal; konten yang ditolak tidak disimpan, hanya kode alasan dan metadata moderasi yang dicatat.

**Batasan:** ini fondasi percakapan berbasis halaman (bukan real-time), belum mendukung lampiran, notifikasi push/email, deteksi obfuscation yang komprehensif, antrean banding moderasi, atau akses percakapan berbasis seluruh anggota perusahaan. Deteksi pola dapat menghasilkan false positive/false negative dan tidak boleh dianggap sebagai jaminan bahwa transaksi tidak dapat dilakukan di luar platform. Jadwal inspeksi/kunjungan lokasi yang transparan dan pencatatan tindak lanjut masih perlu dikembangkan.


## Jadwal inspeksi dan kunjungan lokasi
Pada thread RFQ/order, buyer atau supplier yang menjadi pihak transaksi dapat mengajukan jadwal inspeksi/kunjungan dengan lokasi, tanggal/waktu WIB, dan agenda. Usulan disimpan sebagai catatan transaksi dan pihak lawan menerima notifikasi in-app. Kunjungan fisik diperbolehkan dan tidak dianggap pelanggaran anti-bypass. Fitur ini belum mencakup konfirmasi/penjadwalan ulang dua arah, check-in, daftar peserta, atau laporan hasil inspeksi.


## Workspace organisasi dan akses berbasis peran — RC13
AlatHub kini memperluas akses transaksi untuk anggota aktif dalam satu organisasi buyer atau supplier. Dashboard RFQ, quotation, order, riwayat revisi, sengketa, listing, dan invoice supplier menggunakan daftar anggota aktif organisasi. Aksi sensitif diperiksa berdasarkan role di server. Owner/company admin dapat mengubah peran, menangguhkan/mengaktifkan anggota, mencabut undangan, mengalihkan kepemilikan, dan melihat audit aktivitas organisasi.

Quotation supplier dibatasi satu klaim per organisasi untuk setiap RFQ; quotation lama dibackfill ke tabel klaim organisasi. Notifikasi transaksi utama dikirim kepada anggota aktif organisasi, bukan hanya akun pemilik record.

**Batasan:** beberapa operasi administratif dan integrasi eksternal masih perlu acceptance/security review. Satu akun tetap hanya dapat menjadi anggota satu organisasi. Multi-company switching, automated email untuk seluruh jenis notifikasi, dan semua kemungkinan route non-dashboard belum dianggap selesai sampai audit dan pengujian akhir. Email undangan kini tersedia secara opsional melalui SMTP STARTTLS/SSL.


### Pengelolaan organisasi lanjutan
Owner dapat mengalihkan kepemilikan organisasi kepada anggota aktif; owner lama otomatis menjadi Company Admin. Undangan aktif/kedaluwarsa/dicabut dapat dikelola, tautan undangan dapat dibuat ulang dengan token baru (token lama dicabut), dan perubahan dicatat dalam audit organisasi. 


## Pengiriman dan goods receipt — RC14
Supplier dapat mencatat ekspedisi/armada, nomor referensi, estimasi tiba, keberangkatan, dan status tiba. Buyer yang berwenang mencatat goods receipt sebagai diterima, diterima sebagian, atau ditolak beserta catatan pemeriksaan. Riwayat pengiriman bersifat append-only. Penyelesaian order oleh supplier kini mensyaratkan seluruh pengiriman aktif memiliki penerimaan buyer yang tercatat; pengiriman yang ditolak ditutup sebagai cancelled sehingga supplier dapat mengirim pengganti.


## Klaim garansi — RC15
Setelah order selesai, buyer dengan hak akses yang sesuai dapat membuka klaim berdasarkan ketentuan garansi pada quotation yang diterima. Supplier dapat memeriksa, menyetujui, menolak, dan menandai klaim selesai. Seluruh perubahan status dan catatan disimpan dalam event log append-only dan hanya terlihat oleh anggota aktif kedua perusahaan.


## Invoice komersial supplier — RC16
Supplier dapat menerbitkan invoice terkait order dengan nomor invoice, subtotal, pajak, total, dan jatuh tempo. Sistem membatasi akumulasi invoice agar tidak melebihi nilai PO/quotation yang diterima. Buyer dapat mengakui invoice atau mengajukan sengketa; supplier dapat membatalkan invoice yang belum diakui dengan alasan tercatat. Nomor invoice unik pada tingkat organisasi supplier. Fitur ini belum memproses pembayaran dan bukan faktur pajak.


## Moderasi kontak lintas alur — RC17
Pemeriksaan awal informasi kontak kini diterapkan pada listing, RFQ, quotation, pesan, jadwal kunjungan, pengiriman, sengketa, klaim garansi, dan catatan invoice. Sistem menolak sebagian pola nomor telepon, email, akun sosial, dan tautan eksternal sebelum disimpan. Konten yang diblokir tidak disimpan. Pemeriksaan berbasis pola tidak menjamin deteksi sempurna dan belum melakukan OCR/scan seluruh lampiran.


Moderation yang memblokir input juga mencatat metadata konteks, akun pelaku, dan kategori deteksi tanpa menyimpan isi yang ditolak. Catatan ini dapat digunakan untuk audit pola penyalahgunaan dan evaluasi false positive.
Pengguna kini dapat mengajukan banding atas event miliknya melalui menu Banding moderasi. Admin meninjau penjelasan, memberi keputusan dengan alasan, dan sistem mengirim notifikasi. Input asli yang diblokir tetap tidak disimpan; banding yang diterima hanya berlaku untuk kasus tersebut dan tidak otomatis menjadi whitelist.


Admin AlatHub juga memiliki antrean mediasi untuk klaim garansi dan sengketa invoice komersial. Keputusan mediasi disimpan dalam riwayat invoice/klaim dan notifikasi dikirim ke kedua organisasi.


## Bukti transaksi privat — RC19
Setiap order memiliki workspace bukti transaksi yang dapat dibuka dari halaman pengiriman, klaim garansi, atau invoice. Buyer dan supplier yang menjadi pihak order dapat mengunggah foto bukti sesuai izin organisasinya; anggota aktif kedua organisasi dan admin dapat melihat lampiran tersebut. Bukti dikaitkan ke record pengiriman, klaim garansi, atau invoice, diberi nama acak, hash SHA-256, dan disimpan pada direktori privat. Unduhan memakai cache-control private/no-store.

Untuk mengurangi risiko file berbahaya dan kebocoran metadata, workflow ini hanya menerima JPG/PNG/WEBP, melakukan decode dan re-encode gambar, serta membuang EXIF/GPS dan metadata tertanam. PDF, dokumen Office, dan file arsip belum diterima sebagai bukti transaksi. OCR belum tersedia sehingga teks nomor telepon, email, QR kontak, atau tautan yang terlihat di dalam foto tetap harus dihindari. Fitur ini tidak mengklaim deteksi bypass 100%.


## Pembayaran marketplace — status integrasi
Pembayaran live belum diaktifkan. AlatHub tidak menahan dana sendiri. Kandidat arsitektur dan prasyarat onboarding provider, sub-account supplier, KYC, split rules, webhook, settlement, refund, dan chargeback dijelaskan di [PAYMENT_PROVIDER_READINESS.md](docs/PAYMENT_PROVIDER_READINESS.md). Nilai API key, webhook token, dan ID split rule tidak boleh ditebak atau disimpan di repository.


## Email undangan organisasi — RC21
Undangan anggota perusahaan dapat dikirim melalui SMTP STARTTLS/SSL yang dikonfigurasi pada environment secret hosting. Jika SMTP belum tersedia, tautan satu kali tetap ditampilkan untuk dibagikan secara privat. Secret SMTP tidak disimpan di repository.
