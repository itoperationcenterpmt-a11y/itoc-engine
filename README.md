<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/assets/tera-logo-dark.png">
    <img src="docs/assets/tera-logo-light.png" alt="TERA, Dashboard Terpusat IT" width="380">
  </picture>
</p>

<p align="center">
  Kondisi jaringan, keamanan, perangkat, dan tiket seluruh cabang <b>Pelindo Multi Terminal</b> dalam satu layar.<br>
  Dikelola oleh IT Operation Center.
</p>

<p align="center">
  <a href="#menjalankan">Menjalankan</a> ·
  <a href="#menu">Menu</a> ·
  <a href="#hak-akses">Hak akses</a> ·
  <a href="#laporan-dan-notifikasi">Laporan dan notifikasi</a> ·
  <a href="#produksi">Produksi</a> ·
  <a href="#dokumentasi">Dokumentasi</a>
</p>

---

## Cara kerja

```mermaid
flowchart LR
  S["Sumber data<br>PRTG, Zabbix, ManageEngine, Panorama,<br>Trend Micro, Ruckus, Milestone, Uptime Kuma"] --> W[Worker]
  W --> D[(PostgreSQL)]
  D --> A[API]
  A --> B["Dashboard dan TV"]
  A --> R["Laporan<br>PDF, Excel, PowerPoint"]
  W --> N["Email, Telegram, WhatsApp"]
```

Worker mengambil data dari sumber secara berkala, API menghitungnya, dan browser hanya menampilkan hasilnya. Target, lokasi, personel, dan role diatur dari menu **Admin**, bukan di kode.

Teknologi: Python (FastAPI), PostgreSQL 16, JavaScript tanpa framework, Docker Compose.

## Menjalankan

```bash
cp .env.example .env          # isi DB_PASSWORD, ITOC_JWT_SECRET, dan kredensial sumber data
docker compose up -d --build  # database, API, dan worker
docker compose exec api python -m app.cli create-user superadmin1 "Super Admin 1" superadmin --email=superadmin1@perusahaan.co.id
```

Buka `http://localhost:8000`, masuk dengan password awal yang tercetak, lalu ganti passwordnya. Skema database dan konfigurasi awal dibuat otomatis.

Untuk mencoba tanpa sumber data, isi data contoh (jangan di produksi):

```bash
docker compose exec api python -m app.cli seed-demo
```

## Menu

| Menu | Isi |
|---|---|
| **Overview** | Kondisi semua lokasi dan hal yang perlu perhatian |
| **Management Summary** | Ringkasan kinerja IT untuk manajemen |
| **Network** | ISP, WiFi, Internet Usage, Web Availability |
| **Cyber Security** | NDR (Panorama) dan XDR (Trend Micro) |
| **Devices** | Perangkat jaringan, CCTV, dan perangkat operasional |
| **Ticketing** | Tiket, SLA, dan peringkat teknisi dari ManageEngine |
| **Operations** | Jadwal tim, Handover, Incidents |
| **Report** | Unduh laporan, Insights (termasuk Duty Report), Data Completeness |
| **Admin** | Akses, sumber data, target, notifikasi, dan sistem |

**Mode TV** menampilkan slide bergantian untuk layar monitoring. Tiap tampilan (default, management, NOC, security, cabang) punya urutan slide sendiri, diatur di Admin → System → TV View.

**Theme** ada empat: Default, Command, Lanes, dan Control Room. Tiap orang memilih sendiri di menu profil; theme bawaan untuk semua orang diatur di Admin → System → Branding & Icons → Theme & Colors. Isi halaman dan hak akses sama di semua theme. Mode TV menampilkan slide dan angka yang sama, dengan susunan khas tiap theme: Command (kolom kiri, tabel semua lokasi), Lanes (foto pelabuhan, lajur), Control Room (jam di tengah, peta, papan LED).

## Hak akses

| Role | Lokasi | Bisa mengubah data | Menu |
|---|---|---|---|
| Super Admin | Semua | Ya, termasuk Admin | Semua |
| ITOC Teams | Semua | Ya | Semua; Admin hanya baca |
| ITOC Shift | Semua | Ya | Semua kecuali Management Summary, Data Completeness, dan Admin |
| IT Care | Head Office | Tidak | Overview, Network (tanpa WiFi), Devices, Ticketing, Operations (tanpa Handover), Report |
| EOS Branch | Lokasi di akunnya | Tidak | Sama dengan IT Care |
| Management | Semua | Tidak | Tanpa WiFi, Handover, Data Completeness, dan Admin |
| WiFi Viewer | Semua | Tidak | Hanya WiFi |

Ini susunan bawaan. Super Admin dapat mengubahnya di Admin → Access → Roles. Batas menu dan lokasi diperiksa di server, bukan hanya disembunyikan di layar.

## Laporan dan notifikasi

- **Laporan** diunduh sebagai PDF, Excel, atau PowerPoint, dengan angka yang sama seperti di dashboard.
- **Duty Report** merangkum satu shift, satu hari, atau satu bulan untuk ITOC, EOS, dan IT Care.
- **Laporan terjadwal** dikirim lewat email, Telegram, WhatsApp, atau webhook, dan tersimpan di arsip TERA.
- **Peringatan**: temuan kritis dikirim langsung, sisanya menjadi ringkasan berkala. Ada jam tenang, pesan pulih, dan eskalasi.

Semua pengaturan notifikasi hanya untuk Super Admin. Cara menyiapkannya ada di [Panduan Notifikasi](docs/Panduan-Notifikasi.md).

## Produksi

**Sebelum dipakai**

- [ ] `.env`: isi `DB_PASSWORD`, `ITOC_JWT_SECRET`, dan `ITOC_SECRET_KEY` dengan string acak panjang, lalu set `ITOC_ENV=production`.
- [ ] HTTPS: pakai proxy yang sudah ada ([contoh Caddy](deploy/Caddyfile.example)) atau jalankan `docker compose --profile proxy up -d` dengan sertifikat di `certs/`.
- [ ] Backup harian terenkripsi: ikuti [Panduan Backup](docs/Panduan-Backup.md), lalu uji pemulihannya.
- [ ] `ui.public_url` di Admin → Operations → Targets & Parameters, supaya pesan membawa tautan ke TERA.
- [ ] Hapus akun uji, lalu periksa hasil `docker compose exec api python -m app.cli security-check`.

**Memperbarui versi**, setelah backup:

```bash
git pull
docker compose build api worker
docker compose up -d --no-deps api worker
```

Perubahan skema database dijalankan otomatis saat API menyala.

## Dokumentasi

| Dokumen | Untuk |
|---|---|
| [User Manual](docs/02-User-Manual-TERA-Dashboard.docx) | Pengguna (edisi November 2026) |
| [Panduan Notifikasi](docs/Panduan-Notifikasi.md) | Email, Telegram, WhatsApp, dan jadwal laporan |
| [Tutorial Integrasi](docs/Tutorial-Integrasi.md) | Menghubungkan sumber data |
| [Panduan Backup](docs/Panduan-Backup.md) | Backup, pemulihan, dan ganti kunci |
| [Panduan Keamanan](docs/Panduan-Keamanan.md) | Pengamanan server dan akun |
| [Panduan SSO](docs/Panduan-SSO.md) | Login lewat SSO |
| [Referensi Teknis](docs/Referensi-Teknis.md) | Struktur kode, API, unggah manual, dan tes |

---

<p align="center"><sub>IT Operation Center · Divisi Teknologi Informasi · PT Pelindo Multi Terminal</sub></p>
