# Referensi Teknis

Rincian untuk pengembang dan admin aplikasi. Ringkasannya ada di [README](../README.md).

## Struktur

```
backend/app/
  main.py, routers/    API: auth, dashboard, report, insight, ops (jadwal), delivery (notifikasi), admin, ingest, integrations, share, sso, system, wifi
  models.py            skema PostgreSQL
  store.py             konfigurasi dari database beserta cache-nya
  views.py, calc/      angka tiap halaman
  ingest/              konektor sumber data dan unggah manual
  insight.py           temuan otomatis
  report*.py           laporan PDF, Excel, PowerPoint; shift_report.py untuk Duty Report
  deliver.py           antrean pengiriman; alerts.py aturan peringatan; channels.py Telegram dan WhatsApp; mailer.py, mailhtml.py email
  chatbot.py           bot Telegram; commands.py perintah chat
  jobs.py, worker.py   penjadwal
  cli.py               perintah admin (`python -m app.cli`)
backend/migrations/    revisi skema (Alembic)
backend/seed/defaults.json   nilai awal konfigurasi
backend/tests/         unit test
frontend/              index.html dan JavaScript per halaman (page-*.js), tanpa proses build
deploy/                contoh proxy dan layanan backup
```

## Konfigurasi di database

| Yang diatur | Tabel atau parameter |
|---|---|
| Menu dan urutannya | `module` |
| Role dan hak akses | `role` (`modules`, `can_write`, `uploads`, `is_admin`, `admin_view`, `scope`) |
| Lokasi, personel, tim, shift | `site`, `person`, `team`, `shift`, parameter `rotation` |
| ISP, target SLA, kapasitas link | `isp`, `sla_target`, `prtg_sensor` |
| Jaringan, ticketing, keamanan, handover, perangkat | parameter `net.*`, `sd.*`, `soc.*`, `ho.*`, `dev.*` |
| Tampilan, laporan, masa simpan data | parameter `ui.*`, `report.*`, `retention.*` |
| Keterangan rumus | `formula` |
| Alamat, interval, dan pemetaan field sumber data | `data_source` |

Setiap perubahan lewat Admin tercatat di `audit_log` dan angka dihitung ulang.

## Unggah data mentah

Menu **Report → Data Completeness → Raw Data Upload** menerima file apa adanya dari sumber, sebagai cadangan bila API bermasalah:

| Sumber | File | Catatan |
|---|---|---|
| Cyber Security · Panorama | CSV custom report (11 laporan), banyak file sekaligus atau satu `.zip` | Jenis laporan dikenali dari header; file identik tidak dihitung dua kali |
| Ticketing · ManageEngine | Ekspor request `.xls` / `.xlsx` | Upsert per Request ID, aman diunggah ulang |
| Network · PRTG | PDF laporan sensor (satu laporan = satu hari, semua Part), banyak file atau `.zip` | Tanggal dari Report Time Span; tersimpan per sensor per hari; tidak bisa dipilah per shift; hari yang sudah punya data per jam dari API tidak ditimpa |

## Duty Report (Report → Insights → Duty Report)

Satu laporan per periode (per shift, hari tugas, 24 jam, 7/30 hari, bulan) untuk dua pembaca: **tim shift** (detail: carry-over tiket yang lewat/mendekati SLA, perangkat masih down, temuan belum di-ack, handover terbuka, timeline kejadian, tindakan, tiket lewat target SLA) dan **manajemen** (ringkas: KPI vs target, perbandingan dengan kemarin dan rata-rata 7 hari, sorotan, risiko). Tersedia untuk **ITOC** (semua lokasi, plus keamanan bila role boleh melihat SOC/XDR), **EOS** (satu cabang atau semua cabang), dan **IT Care** (Head Office). Akun yang terkunci ke satu lokasi (EOS, IT Care) selalu mendapat laporan lokasinya sendiri; server yang menegakkan ini.

Hasilnya sama di semua saluran karena dibuat dari satu model (`backend/app/shift_report.py`): teks WhatsApp/Telegram (salin dari halaman atau `GET /api/insights/shift-report?format=text`), PDF, dan Excel. Catatan operator ikut masuk ke ketiganya. Teksnya berbahasa Inggris (angka tetap gaya TERA), dan teks yang disalin memuat link yang membuka laporan yang sama (`#insight?ins=report&scope=…&area=…&aud=…`). Tab di sebelahnya, **Quick Summary**, adalah ringkasan teks per topik (Indonesia).

Jadwal laporan ada di Admin → Notifications → Scheduled Reports: per shift (tentang shift yang baru selesai), harian (hari tugas kemarin), mingguan (7 hari tugas sebelumnya), atau bulanan (bulan sebelumnya; tanggal 31 = hari terakhir bulan). Lokasi kosong = ITOC, Head Office = IT Care, cabang = EOS. Email dan Telegram membawa berkasnya; WhatsApp dan webhook membawa tautan unduhan (butuh `ui.public_url`). Satu periode hanya dikirim sekali; jadwal yang terlewat karena restart dikirim menyusul paling lambat 2 jam (shift) atau 6 jam (lainnya).

## Laporan

- Grafik laporan adalah widget: kode menyediakan datanya (`key`), sedangkan judul, jenis, urutan, dan preset diatur di Admin → System → Menus & Widgets.
- PowerPoint memakai `backend/assets/template_pelindo.pptx` (slide 1 = sampul, slide 2 = header isi, slide terakhir = penutup). Teks sampul dan kontak ada di parameter `report.company`, `report.subtitle`, dan `report.contact`. Setelah mengganti template, build ulang image.

## Perangkat (Zabbix)

- Kategori mengikuti prefix host group; labelnya di parameter `dev.kind_labels`.
- Lokasi diambil dari kode di nama grup lewat Admin → Data Sources → Mapping. Kode baru terisi otomatis saat sinkron; lokasinya diisi bila masih kosong.
- Peta memakai koordinat lokasi dan `frontend/assets/id-map.json` (Natural Earth 1:50m, domain publik), tanpa server peta dari internet.

## API

- `POST /api/auth/login`
- `GET /api/config`: konfigurasi untuk frontend sesuai role
- `GET /api/view/{halaman}?from=&to=&shift=&site=`: angka halaman
- `GET /api/insights/shift-report`: Duty Report
- Dokumentasi interaktif di `/docs` mati secara bawaan; nyalakan sementara dengan `ITOC_DOCS=true` bila perlu.

## Tes

```bash
cd backend && pip install -r requirements-dev.txt && python -m pytest -q tests
```

**Skala tampilan** (`frontend/app.css`): huruf 11, 12, 13, 15, 17, 20 px (angka besar 24, 32); jarak 2, 4, 6, 8, 12, 16, 20, 24, 32 px; di layar 900 px ke bawah setiap tombol minimal 44 px. `tests/test_style_scale.py` gagal bila ada ukuran huruf atau jarak di luar skala. Layar TV dan halaman login dikecualikan karena dipaskan ke satu layar.

Tes ini tidak membutuhkan database. Isinya jendela shift dan hari tugas, SLA jam kantor dan on-hold, model Duty Report, serta aturan notifikasi.

## Catatan

- Waktu disimpan sebagai jam lokal tanpa zona; selisih zona di parameter `tz_offset_hours`.
- Cache hasil hitung ada di memori tiap proses, dan paling lambat 60 detik mengikuti perubahan di proses lain.
- Akun uji per role: `python -m app.cli seed-users`. Hanya untuk uji, dan diblokir saat `ITOC_ENV=production`.
- Revisi skema baru: `alembic revision --autogenerate -m "..."`, lalu `python -m app.cli migrate`.
