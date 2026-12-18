# AlatHub Digital — konfigurasi pembayaran Midtrans

## Status

Edge Functions berikut sudah tersedia pada proyek Supabase AlatHub:

- `digital-create-payment` — membuat pesanan dan Snap checkout dari server.
- `midtrans-digital-webhook` — memverifikasi notifikasi Midtrans dan memperbarui status pembayaran.
- `digital-download` — menerbitkan tautan unduhan privat selama 120 detik hanya untuk pemilik pesanan yang berstatus lunas.

File sumbernya berada di `supabase/functions/`. Jangan menaruh kredensial Midtrans di GitHub, HTML, JavaScript frontend, atau percakapan.

## 1. Tambahkan secrets di Supabase

Buka Supabase Dashboard untuk project `bscyszxiowufuikpzbdi` → **Edge Functions** → **Secrets**. Tambahkan:

| Nama secret | Isi |
|---|---|
| `MIDTRANS_SERVER_KEY` | Server Key dari Midtrans Access Keys |
| `MIDTRANS_SIGNATURE_KEY` | Signature Secret Key dari Midtrans Access Keys |
| `MIDTRANS_IS_PRODUCTION` | `false` untuk Sandbox; ubah ke `true` hanya setelah uji Sandbox lulus |

Supabase menyediakan konfigurasi project untuk Edge Functions. Jangan menyalin Service Role Key ke frontend atau repository.

## 2. Atur URL notifikasi di Midtrans

Untuk tahap uji Sandbox, atur Payment Notification URL ke:

`https://bscyszxiowufuikpzbdi.supabase.co/functions/v1/midtrans-digital-webhook`

Gunakan HTTPS dan pastikan URL tidak mengandung spasi atau karakter tambahan.

## 3. Uji Sandbox sebelum Production

1. Tambahkan kredensial Sandbox pada secrets Supabase.
2. Pastikan `MIDTRANS_IS_PRODUCTION=false`.
3. Login sebagai akun pembeli.
4. Buka menu Produk Digital dan pilih produk yang telah disetujui Admin.
5. Klik **Beli & Bayar** dan selesaikan transaksi Sandbox.
6. Pastikan notifikasi Midtrans tercatat dan pesanan berubah menjadi **Lunas**.
7. Pastikan pembeli dapat mengunduh file.
8. Pastikan akun lain, pesanan pending, dan pesanan gagal tidak dapat mengunduh file.

Jangan mengaktifkan Production sebelum seluruh pengujian tersebut lulus.

## Catatan keamanan

- Server Key dan Signature Secret Key hanya berada di Supabase Edge Function secrets.
- Webhook tidak menerima JWT pengguna; autentikasinya menggunakan Signature Key Midtrans dan pemeriksaan status transaksi ke API Midtrans.
- Status lunas tidak ditentukan oleh redirect browser.
- File berada di bucket privat. Tautan unduhan bertanda tangan berlaku 120 detik.
- HTML dijual sebagai file unduhan; tidak dijalankan sebagai halaman pada origin AlatHub.
