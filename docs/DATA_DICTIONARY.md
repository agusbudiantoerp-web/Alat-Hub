## schema_migrations
Riwayat versi skema yang telah diterapkan oleh proses inisialisasi database.
- `version`: nomor versi migrasi.
- `name`: nama perubahan skema.
- `applied_at`: waktu pencatatan UTC.
Periksa dengan `flask --app app db-status`. Pencatatan ini belum menggantikan migration framework lintas-engine.

# AlatHub Data Dictionary

Dokumen ini menggambarkan skema SQLite yang digunakan oleh branch development.

## users
Akun buyer, supplier, dan admin.
- `id`: primary key.
- `email`: unik, disimpan lowercase.
- `password_hash`: hash Werkzeug; tidak menyimpan password asli.
- `role`: buyer, supplier, admin.
- `company`: nama perusahaan/organisasi.
- `phone`: nomor kontak; wajib saat registrasi buyer/supplier baru dan dapat diperbarui melalui profil; dibagikan kepada pihak lawan transaksi setelah quotation diterima dan order terbentuk.
- `active`: 1 aktif, 0 dinonaktifkan.

## listings
Listing yang dibuat supplier.
- `supplier_id`: pemilik listing.
- `kind`: equipment atau parts.
- `deal_type`: sale atau rent; rental hanya untuk alat berat.
- `title`, `description`, `category`, `brand`, `model`: informasi produk/unit.
- `location`: lokasi dalam teks bebas.
- `price`, `price_unit`: harga indikatif dan basis harga.
- `condition`, `part_number`, `stock`, `capacity`, `manufacture_year`, `warranty`, `availability`: atribut tambahan alat/part.
- `image_filename`: nama file foto yang disimpan di persistent upload storage; file name dibuat acak dan tidak menggunakan nama file pengguna.
- `moderation_note`: alasan moderasi admin, terutama alasan penolakan listing, ditampilkan kepada supplier.
- `status`: pending, approved, rejected, inactive.
Listing publik wajib approved dan pemilik akun aktif.

## rfqs
Permintaan penawaran dari buyer.
- `buyer_id`: pemilik RFQ.
- `kind`, `deal_type`, `category`: kebutuhan yang digunakan untuk mencocokkan supplier.
- `quantity`, `unit`, `location`, `needed_by`, `specification`: detail kebutuhan.
- `status`: open atau awarded.

## quotes
Penawaran supplier untuk satu RFQ.
- `rfq_id`, `supplier_id`: relasi RFQ dan supplier.
- Unique constraint: satu record quotation per kombinasi RFQ/supplier; revisi saat status masih submitted memperbarui record yang sama.
- `price`, `currency`, `price_unit`: nilai dan basis penawaran. Currency default IDR.
- `lead_time`: estimasi pemenuhan/durasi; bukan masa berlaku.
- `valid_until`: tanggal akhir berlakunya penawaran.
- `status`: submitted, accepted, rejected, expired.

## orders
Order dibuat otomatis saat buyer menerima quotation yang masih berlaku.
- `quote_id`: unik sehingga satu quotation hanya menghasilkan satu order. Satu RFQ dapat memiliki beberapa order attempt jika pemasok sebelumnya menolak.
- `buyer_id`, `supplier_id`: pihak terkait.
- `status`: awaiting_supplier_confirmation, confirmed, in_progress, completed, cancelled, declined.

## order_events
Riwayat transisi status order. Setiap event mencatat status lama, status baru, aktor, catatan, dan waktu UTC.

## audit_logs
Jejak aksi penting seperti listing submitted/approved/rejected, quote submitted/revised/accepted, order created/transitioned, dan perubahan akun.

## login_attempts
Pembatasan percobaan login berdasarkan IP, dengan jumlah percobaan, awal jendela, dan waktu lock.

## company_verification_documents
Dokumen verifikasi perusahaan yang dikirim supplier.
- `user_id`: akun supplier pemilik dokumen.
- `document_type`: nib, npwp, deed, atau other.
- `stored_filename`: nama acak pada penyimpanan privat; bukan nama asli file.
- `original_filename`, `mime_type`: metadata file untuk tampilan dan download.
- `status`: pending, approved, rejected.
- `review_note`, `reviewed_at`, `reviewer_id`: catatan dan jejak pemeriksaan admin.
Akses download dibatasi pada supplier pemilik dan admin. Status approved berarti dokumen disetujui dalam review internal AlatHub, bukan hasil verifikasi ke instansi pemerintah.

## supplier_plan_assignments
Penetapan entitlement listing supplier oleh admin.
- `supplier_id`: akun supplier, satu assignment aktif.
- `plan_code`: starter (default jika belum ada row, 10 listing), growth (50 listing), enterprise (tanpa batas).
- `changed_by`, `changed_at`, `note`: admin penetap, waktu, dan catatan audit.
Ini bukan sistem subscription billing. Tidak ada penagihan atau komisi otomatis.


## transaction_attachments
Bukti foto privat yang dikaitkan ke order dan record delivery, warranty claim, atau commercial invoice.
- `order_id`, `scope_type`, `scope_id`: konteks transaksi dan record tujuan.
- `company_id`, `uploader_id`: organisasi dan anggota pengunggah.
- `stored_filename`: nama acak pada penyimpanan privat.
- `original_filename`, `mime_type`, `byte_size`, `sha256`: metadata bukti yang sudah diproses ulang.
- Record attachment immutable; file hanya diakses pihak aktif dari kedua organisasi pada order atau admin.

## contact_moderation_appeals
Banding pengguna terhadap event filter kontak yang dibuat atas input miliknya.
- `moderation_event_id`, `appellant_id`: event yang diajukan banding dan pemiliknya.
- `explanation`: konteks penjelasan tanpa menyalin informasi kontak.
- `status`: pending, accepted, rejected.
- `reviewer_id`, `decision_note`, `reviewed_at`: keputusan admin.

## contact_moderation_appeal_events
Riwayat pengajuan dan keputusan banding yang append-only; tidak menyimpan konten input asli yang diblokir.
