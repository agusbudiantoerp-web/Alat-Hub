# Matriks Akses AlatHub

Dokumen ini merangkum kontrol akses yang saat ini terlihat pada route Flask di `app.py`. Matriks ini adalah dokumentasi implementasi saat ini, bukan spesifikasi bahwa semua kombinasi sudah lulus pengujian. Setiap perubahan route harus memperbarui dokumen ini dan menambah negative test untuk peran yang ditolak.

## Peran internal perusahaan

| Kapabilitas | Owner | Admin perusahaan | Procurement | Finance | Staff |
|---|---:|---:|---:|---:|---:|
| Melihat dashboard dan data transaksi perusahaan yang berhak diakses | Ya | Ya | Ya | Ya | Ya |
| Mengelola anggota dan undangan tim | Ya | Ya | Ya | Tidak | Tidak |
| Membuat/mengubah listing supplier dan area layanan | Ya | Ya | Ya | Tidak | Tidak |
| Membuat/menutup RFQ dan mengundang/membatalkan undangan supplier | Ya | Ya | Ya | Tidak | Tidak |
| Mengirim pesan RFQ | Ya | Ya | Ya | Baca saja | Baca saja |
| Mengirim pesan order | Ya | Ya | Ya | Tidak | Ya |
| Mengajukan/menentukan penawaran dan menerima quote | Ya | Ya | Ya | Tidak | Tidak |
| Mengunggah dokumen order | Ya | Ya | Ya | Ya | Ya |
| Mengajukan pembayaran buyer | Ya | Ya | Tidak | Ya | Tidak |
| Membuat/memperbarui pengiriman supplier | Ya | Ya | Ya | Tidak | Ya |
| Mencatat penerimaan barang buyer | Ya | Ya | Ya | Tidak | Ya |
| Memperbarui milestone pelaksanaan | Ya | Ya | Ya | Tidak | Ya |
| Mengubah status order ke supplier-confirmed/in-progress | Ya | Ya | Ya | Tidak | Ya |
| Mengonfirmasi selesai atau membatalkan order | Ya | Ya | Ya | Tidak | Tidak |
| Membuka sengketa order | Ya | Ya | Ya | Ya | Ya |
| Membuka klaim garansi (buyer) | Ya | Ya | Ya | Tidak | Tidak |
| Merespons klaim garansi (supplier) | Ya | Ya | Ya | Tidak | Ya |
| Mengonfirmasi penyelesaian klaim (buyer) | Ya | Ya | Ya | Tidak | Tidak |

Catatan:
- Akses baca tetap dibatasi pada perusahaan yang menjadi peserta RFQ/order, kecuali route publik atau akses dukungan administrator platform yang memang eksplisit.
- Beberapa halaman read-only tersedia untuk semua anggota perusahaan peserta, termasuk Finance. Ketersediaan baca tidak memberikan hak POST.
- Akses unggah dokumen tidak berarti dokumen publik. File berada di private storage, dibatasi peserta order, diperiksa signature/ukuran, dan dipindai ClamAV sesuai konfigurasi.
- Transisi status order tetap bergantung pada state machine, pembayaran terverifikasi, sengketa aktif, dan refund. Hak internal saja tidak melewati aturan bisnis tersebut.

## Notifikasi

- Setiap akun hanya dapat melihat dan menandai dibaca notifikasi dengan `recipient_user_id` miliknya sendiri.
- Bulk mark-as-read membatasi query ke penerima yang sedang login; ID notifikasi dari pengguna lain ditolak tanpa mengubah statusnya.

## Administrator platform AlatHub

Administrator platform memiliki route administrasi terpisah untuk verifikasi/suspensi perusahaan, moderasi listing, pemeriksaan pembayaran dan pencatatan refund, pengelolaan komisi, penanganan sengketa, audit, serta laporan operasional. Akses admin ke detail order, invoice, dan unduhan dokumen merupakan akses dukungan lintas-order. UI detail order menyembunyikan kontrol/tautan yang khusus untuk peserta transaksi; administrator tidak otomatis menjadi buyer atau supplier.

## Batasan dan pekerjaan yang masih diperlukan

1. Regression coverage mencakup pembatasan finance/staff pada listing dan service area supplier serta RFQ buyer; perluas bertahap menjadi parameterized negative tests untuk seluruh route dan seluruh role, termasuk kombinasi buyer/supplier dan perusahaan lintas akun.
2. Jalankan test suite pada PostgreSQL 16 serta SQLite, dan verifikasi CI dengan log/steps yang tersedia.
3. Audit terus-menerus setiap route baru, terutama route download, export, notifikasi, invoice, refund, dan perubahan state.
4. Uji concurrency pada penerimaan pembayaran, award quote, penutupan RFQ, penerimaan barang, serta perubahan status order.
5. Verifikasi perilaku role di UI dan server secara bersamaan; menyembunyikan form bukan kontrol keamanan tanpa penolakan server-side.

## Status validasi

Pemeriksaan kode dan penambahan regression tests telah dilakukan bertahap. Namun, GitHub Actions pada run terakhir yang terdokumentasi tidak menyediakan steps/log yang dapat diperiksa. Karena itu, matriks ini belum dinyatakan lulus secara menyeluruh dan bukan bukti production readiness.

## Catatan kontrol RFQ dan undangan

- Award/keputusan penawaran membaca ulang status Company buyer di bawah lock RFQ; award juga memeriksa ulang Company supplier. Perusahaan buyer suspended/rejected tidak dapat menerima penawaran atau mengubah keputusan quote.
- Undangan anggota perusahaan diserialisasi dengan lock Company dan dilindungi unique partial index untuk email pending; konflik duplikasi ditangani sebagai pesan, bukan server error.
- Race PostgreSQL tetap harus diuji pada staging; perubahan ini bukan bukti bahwa seluruh concurrency matrix sudah lulus.


### Penguncian perubahan status anggota oleh administrator

- Route perubahan status anggota mengambil lock perusahaan terlebih dahulu, kemudian lock anggota (Company -> User), sama seperti alur suspensi/pemulihan perusahaan.
- Perusahaan harus tetap berstatus verified setelah lock diperoleh; status anggota tidak dapat dipulihkan saat perusahaan suspended/rejected/pending.
- Regression test `test_admin_member_status_change_rejects_suspended_company_even_if_member_session_is_active` memastikan request yang mencapai route tetap ditolak dan tidak menghasilkan audit event perubahan status.
