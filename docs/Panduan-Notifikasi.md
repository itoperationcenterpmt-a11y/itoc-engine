# Notifikasi dan Laporan Otomatis

Semua pengaturan ada di **Admin → Notifications** dan hanya bisa dibuka Super Admin. Setiap perubahan tercatat di Audit Log.

## 1. Persiapan satu kali

1. **Alamat TERA.** Admin → Operations → Targets & Parameters, isi `ui.public_url` (misalnya `https://tera.pelindomultiterminal.co.id`). Tanpa ini pesan tidak membawa tautan ke TERA.
2. **Email.** Tab **Email**: isi server SMTP, lalu kirim email uji.
3. **Telegram.**
   1. Di Telegram, buka `@BotFather`, kirim `/newbot`, lalu salin tokennya. Pakai bot khusus TERA. Bot yang juga dibaca aplikasi lain akan saling berebut pesan.
   2. Tab **Channels**: tempel token, klik **Connect**.
   3. Masukkan bot ke grup, lalu kirim `/start@nama_bot` di grup itu (atau `/start` langsung ke bot untuk perorangan). Grup muncul di Channels dalam beberapa detik; klik **Add**.
   4. Server perlu akses keluar ke `api.telegram.org` port 443.
4. **WhatsApp (opsional).** Lihat bagian 4.
5. **Receivers & Rules.** Daftarkan penerima, lalu klik **Send test**.
6. **Scheduled Reports.** Buat jadwal, klik **Preview** dan **Send test**, baru centang **Active**.

## 2. Aturan pengiriman

| Aturan | Bawaan |
|---|---|
| Temuan kritis | Langsung dikirim, juga pada jam tenang |
| Temuan warning | Hanya ke penerima "Critical and warning"; pada jam tenang ditahan sampai jam tenang selesai |
| Digest | 08:00 dan 16:00 WIB |
| Jam tenang | 22:00 sampai 06:00 WIB |
| Temuan yang sama | Tidak diulang dalam 60 menit |
| Banyak temuan sekaligus | Digabung menjadi satu pesan |
| Pulih | Satu pesan pulih ke penerima yang menerima peringatannya |
| Eskalasi | Temuan kritis yang belum di-acknowledge setelah 30 menit dikirim sekali ke penerima eskalasi |
| Gagal kirim | Dicoba lagi setelah 1, 5, 15, 60, dan 180 menit |

**Memilih jenis dan lokasi.** Di **Receivers & Rules**, tombol **ISP down**, **All internet**, **Devices**, **CCTV**, **SOC**, dan **Ticketing** mencentang jenis yang sesuai; centang bisa diubah satu per satu. Tanpa centang berarti semua jenis. Di bawahnya pilih lokasi. **Send at once** menentukan tingkat yang langsung dikirim; bila sebuah jenis tidak pernah menjadi critical, form memberi tahu dan menyarankan "Critical and warning".

Penerima dengan pilihan lokasi hanya menerima temuan lokasi itu. Temuan yang menyangkut semua lokasi dikirim ke penerima tanpa pilihan lokasi.

## 3. Riwayat dan arsip

- **Delivery Log**: hasil setiap pesan dan alasan bila gagal. Disimpan 90 hari (`retention.notify_days`).
- **Report archive** (di Scheduled Reports): laporan yang pernah dikirim beserta berkasnya. Disimpan 365 hari (`retention.report_archive_days`); laporan bulanan tidak dihapus.

## 4. WhatsApp (WAHA)

WAHA bukan layanan resmi WhatsApp. Pakai nomor terpisah, karena nomor bisa diblokir. TERA membatasi 15 pesan per jam dan 60 per hari; angkanya bisa diubah di Receivers & Rules. Setiap gambar dan berkas dihitung satu pesan.

1. Isi `WAHA_API_KEY` di `.env` dengan string acak panjang. TERA membaca alamat dan kuncinya sendiri dari sini.
2. Jalankan gerbangnya (image sekitar 4 GB, memakai sekitar 0,5 GB RAM saat diam):

   ```bash
   docker compose --profile whatsapp up -d
   ```
3. Tab **Channels** → WhatsApp: klik **Show QR code**, lalu pindai dari ponsel (WhatsApp → Linked devices → Link a device).
4. Setelah tersambung, daftar grup nomor itu muncul. Klik **Add** pada grup yang dituju, atau **+ Add number** untuk nomor perorangan.

Ganti nomor: **Unlink phone**, lalu pindai lagi. Gerbang WAHA di server lain bisa diisi di **Use another gateway**.

## 5. Jadwal laporan

Tab **Scheduled Reports** → **+ Add schedule**: pilih laporan, frekuensi, jam, dan berkas. Satu jadwal bisa dikirim ke email, grup Telegram, dan grup WhatsApp sekaligus; centang tujuannya. Coba dengan **Send test**, lalu centang **Active**.

**Shift Summary** memakai isi Quick Summary. Jadwal harian melaporkan kemarin pukul 00.00–24.00 (Full Day). Telegram dan WhatsApp menerima teks yang sama dengan layar Quick Summary; email menerima angka yang sama dalam bentuk laporan formal. Berkas terlampir adalah Duty Report.

**CCTV** dan **Network devices** (Quick Summary) melaporkan satu bidang: online dari total per cabang, gangguan massal, dan perangkat yang belum pulih. PDF berisi gambarnya, Excel berisi daftar lengkap semua perangkat.

Centang **Images in the message** untuk menyertakan gambar. Semua jenis laporan punya gambar kecuali **Ticketing**; laporan di luar Quick Summary (misalnya Full Report) membawa gambar Quick Summary bidangnya. Jadwal yang dibuat sebelum fitur ini ada otomatis ikut mengirim gambar setelah TERA diperbarui.

| Saluran | Urutan |
|---|---|
| WhatsApp, Telegram | Gambar, teks, lalu berkas |
| Email | Gambar tampil di badan email, berkas menjadi lampiran |

Bila WhatsApp menolak sebuah gambar atau berkas, teksnya tetap terkirim. Berkas yang ditolak diganti tautan 72 jam bila `ui.public_url` sudah diisi. Keterangannya ada di Delivery Log.

Gambar yang sama bisa dibuat dan disalin di **Insights → Quick Summary**, untuk semua jenis ringkasan. Excel tersedia untuk CCTV, Network devices, dan EOS satu cabang.

Jam digest peringatan diatur terpisah di **Receivers & Rules**.

## 6. Salinan database

Bila database disalin ke server lain (misalnya PROD ke DEV), salinan itu tidak mengirim apa pun. Halaman Channels menampilkan keterangannya, dan pengiriman baru berjalan setelah Super Admin menekan **Send from this server**. Bila server memang dipindah, tekan tombol itu di server yang baru.

## 7. Bila pesan tidak terkirim

| Keterangan | Tindakan |
|---|---|
| The worker is not running | `docker compose up -d worker` |
| Sending is turned off | Channels → **Turn on** |
| Telegram: Problem | Token salah, bot dipakai aplikasi lain, atau server tidak bisa ke `api.telegram.org` |
| WhatsApp: Not connected | **Show QR code**, lalu pindai ulang |
| The WhatsApp service is not running | `docker compose --profile whatsapp up -d` |
| Failed di Delivery Log | Buka **View** untuk alasannya, perbaiki, lalu kirim ulang |
