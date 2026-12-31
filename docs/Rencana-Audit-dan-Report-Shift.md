# Rencana kerja: hasil audit TERA dan pengayaan Report Shift

Dokumen serah terima untuk agent/developer berikutnya. Berisi hasil audit lengkap (fitur, keamanan, UI/UX), keputusan yang sudah diambil pemilik produk, urutan kerja, dan spesifikasi fitur baru **Shift Report yang diperkaya**.

- Dibuat: 6 Des 2026, dari sesi audit read-only (belum ada kode aplikasi yang diubah).
- Branch saat audit: `DEV-UI`. Saat itu ada perubahan belum di-commit milik pemilik di `backend/app/report.py`, `report_export.py`, `report_pptx.py`, dan 3 file `.pptx` di `docs/`. **Jangan menimpa atau me-revert perubahan itu.** Tanyakan dulu apakah sudah di-commit sebelum mulai.
- Tanda ✔ = sudah dicocokkan langsung ke kode. Tanpa tanda = hasil audit, cek lagi sebelum diubah.

---

## 0. Status implementasi (7 Des 2026, branch DEV-UI)

Semua fase sudah dikerjakan dalam satu putaran atas permintaan pemilik. Tambahan keputusan: Shift Report juga harus bisa dipakai **EOS dan IT Care**, bukan hanya ITOC. Item yang **belum** dikerjakan dan alasannya ada di 0.2.

### 0.1 Selesai

| Item | Perubahan utama |
|---|---|
| Fase 0 | `backend/tests/` (pytest, tanpa DB) dan `backend/requirements-dev.txt` |
| F1 + F10 | `ShiftClock.bounds/span` (`timeutil.py`). Ticketing dan PRTG memakai hari tugas saat shift dipilih. Kejadian PRTG yang beririsan dengan jam shift ikut dihitung |
| F2 | `calc/sla.py` `_hold_office`: on-hold hanya dikurangi porsi jam kantornya (asumsi: on-hold tersebar merata, karena ManageEngine hanya memberi total) |
| F3 | `/api/sla-risk` memakai aturan target yang sama dengan Ticketing. Tiket tanpa target tidak lagi tampil "breach" (`no_target` di respons) |
| F4 | Scheduler ditulis ulang (`routers/ops.py`): `occurrence`/`is_due`, kunci periode `last_period`, catch-up dalam batas waktu, advisory lock, riwayat `report_run`, tanggal 31 di-clamp. Frekuensi `shift` melaporkan shift yang baru selesai |
| F5 | Zabbix tidak menghapus inventaris bila lebih dari 50% host hilang sekaligus |
| F6 | Notifikasi sinkron gagal hanya saat status berubah, plus pengingat per `notify.sync_failed_repeat_h` jam |
| F7 | `db.advisory_lock` (lock sesi di koneksi tersendiri) untuk sinkron dan insight |
| F8 | XDR: backlog hanya critical/high tanpa kolom `raw`. "Stale" dihitung dari sinkron sukses terakhir |
| F9 | Availability Devices: penyebut ikut menghitung perangkat yang punya downtime meski sudah dihapus atau dinonaktifkan |
| F11 | ManageEngine tidak menghapus tiket bila lebih dari 5% hilang sekaligus |
| F12, S1, S17 | Backup/restore memakai `pg_dump -Fc` dan `pg_restore`, upload dan unduhan di-stream ke file sementara, pre-restore dienkripsi `age` bila `BACKUP_AGE_RECIPIENT` diisi (`age` sudah ditambahkan ke Dockerfile) |
| S2 | `report_export.defuse_formulas` dijalankan pada semua xlsx |
| S3, S4, S6 | Cek lokasi di aksi Insight dan penutupan Handover. Tab Jadwal mengikuti lokasi user. Nomor HP hanya untuk role yang membuka Jadwal. Ringkasan/command dengan jenis "full" otomatis menjadi tampilan lokasi untuk akun yang terkunci lokasi |
| S5 | SSO: verifikasi id_token lewat JWKS (iss, aud, nonce), `email_verified` wajib, `allowed_domains` wajib |
| S7, S16 | `DB_PASSWORD` wajib di compose, `ITOC_FORWARDED_ALLOW_IPS`, cek tambahan di `secaudit.py` |
| S8–S15 | `token_version` (logout dan ganti password mencabut token), `must_change_pw` di server, backoff login, kunci rate limit, netguard IPv6-mapped plus validasi config `data_source`, URL webhook tidak bocor di error, sanitasi SVG berbasis parser, disconnect WiFi per lokasi |
| Fase 3 | `backend/app/shift_report.py`, endpoint `GET /api/insights/shift-report` (json/text/pdf/xlsx), tab **Shift Report** di Insights, share link tipe `shift`, form jadwal (pembaca, lampiran, hari mingguan/bulanan), migrasi `0097` (kolom jadwal, `report_run`, modul `insight` untuk role `eos` dan `itcare`, parameter baru) |
| EOS / IT Care | Role `eos` dan `itcare` sekarang bisa membuka Insights. Server mengunci ke lokasinya: temuan, riwayat, summary, dan Shift Report hanya untuk lokasi itu. Tanpa temuan keamanan. Rankings dan Location Health disembunyikan karena membandingkan semua lokasi |
| U1, U2 | Kartu error "Couldn't load this data" plus "Try again", pesan error API yang lebih jelas, auto-refresh diam (`ui.auto_refresh_sec`, default 90 detik), stempel "Updated HH:MM" |

### 0.2 Belum dikerjakan

- **F13 retensi data:** menghapus data histori adalah keputusan kebijakan. Tentukan dulu berapa lama tiap tabel disimpan.
- **U3 Wall/TV:** opsional, menunggu konfirmasi pemakaian layar dinding.
- **DNS rebinding di netguard:** jarak antara cek dan koneksi belum ditutup (tercatat di `Panduan-Keamanan.md`).
- **Restore sebagai non-superuser:** butuh role DB terpisah dan `ITOC_RESTORE_DATABASE_URL` di server.
- **`.env` server** (`DB_PASSWORD`, `ITOC_ENV=production`): harus diubah pemilik server.
- **Logout mencabut semua sesi akun itu** (desain `token_version`). Akun yang dipakai bersama di TV/Wall ikut ter-logout bila seseorang klik Sign out di perangkat lain. Pakai akun terpisah untuk layar dinding, atau ubah menjadi "logout semua perangkat" hanya lewat tombol khusus.
- **Status notifikasi sinkron gagal disimpan di memori proses** (`jobs._fail_note`). Setelah worker restart, pesan "pulih" untuk kegagalan sebelum restart tidak terkirim. Bila perlu, simpan di `DataSource`.

### 0.3 Perlu diuji di server (tidak ada PostgreSQL di mesin pengembang)

Tes otomatis tidak menyentuh database. Setelah `docker compose up -d --build` (migrasi 0096 dan 0097 jalan otomatis), cek:

1. Login, logout, ganti password, dan alur password awal.
2. SSO, bila dipakai: konfigurasi wajib punya Issuer URL dan Allowed domains. Untuk Entra, isi `email_verified_optional` bila perlu.
3. Backup unduh `.dump`, lalu restore dari file itu. **File `.sql` lama tidak bisa di-restore lewat UI lagi.**
4. Insights → Shift Report untuk akun ITOC, EOS, dan IT Care, termasuk unduh PDF dan Excel.
5. Jadwal laporan: "Run now" via email dan webhook, lalu cek link lampiran (butuh `ui.public_url`).
6. Ticketing dan NOC dengan filter shift Malam: angkanya harus cocok dengan Handover.

---

## 1. Keputusan pemilik produk (sudah final)

| Topik | Keputusan |
|---|---|
| Arah utama | Memperkaya **Report → Insight → Shift summary** untuk pelaporan harian, lengkap dengan attachment yang relevan |
| Pembaca | **Dua-duanya**: tim shift (detail operasional) dan manajemen (ringkas, tren) |
| Saluran | **Semua**: teks WhatsApp/Telegram (webhook), email dengan lampiran, PDF, xlsx |
| Attachment | **Opsi A saja**: file yang dibuat otomatis oleh sistem (PDF, xlsx, gambar grafik). **Tidak** ada upload file oleh operator |
| UI/UX | Pemilik puas dengan tampilan sekarang. **Tidak ada redesign penuh.** Kerjakan hanya item UI/UX yang urgent (bagian 5) |
| Proses | Diskusi dulu sebelum implementasi. Setiap fase sebaiknya dikonfirmasi ke pemilik sebelum dimulai |

---

## 2. Urutan kerja yang disarankan

| Fase | Isi | Alasan |
|---|---|---|
| **0. Fondasi** | Pasang pytest + tes untuk rumus shift dan SLA (bagian 3.3) | Belum ada tes sama sekali. Fase 1 mengubah rumus inti, jadi butuh jaring pengaman |
| **1. Benarkan angka** | F1 shift Malam, F2 on-hold SLA, F3 countdown SLA, F4 jadwal laporan | Kalau laporan diperkaya sebelum ini, angka summary dan dashboard bisa berbeda |
| **2. Keamanan prioritas** | S1 restore, S2 formula Excel, S3 scope lokasi, S4 data personel, konfigurasi `.env` | S2 wajib sebelum ada attachment xlsx baru |
| **3. Shift Report diperkaya** | Bagian 4 | Fitur utama yang diminta |
| **4. UI/UX urgent** | U1 error vs kosong, U2 data basi | Bisa paralel dengan fase 3 karena filenya berbeda |
| **5. Sisa** | Item Medium/Low lain, retensi data, observability | Tidak mendesak |

---

## 3. Temuan audit

### 3.1 Fitur dan kebenaran angka

**F1 ✔ Filter shift Malam memakai hari yang salah (Tinggi)**
- Lokasi: `backend/app/calc/servicedesk.py:103`, `backend/app/calc/network.py:77` dan `:153`.
- Masalah: data difilter dengan tanggal kalender `[d_from 00:00, d_to+1 00:00)` lalu `clk.shift_of(hour) == shift`. Shift Malam (22:00–06:00/08:00) melewati tengah malam.
- Contoh: filter "5 Des + Malam" berisi 00:00–pagi tanggal 5 (sisa malam tanggal 4) ditambah 22:00–24:00 tanggal 5. Bagian setelah tengah malam tanggal 6 hilang.
- Pembanding yang sudah benar: Handover dan Insight memakai `clk.duty_date()` (`backend/app/timeutil.py:60`). Begitu juga `_window()` di `backend/app/insight.py:724`.
- Perbaikan: saat `shift` dipilih, bentuk jendela waktu per hari tugas (mulai shift sampai akhir shift, termasuk hari berikutnya) lalu filter berdasarkan rentang datetime, bukan jam. Sebaiknya buat satu helper di `timeutil.py` (misalnya `shift_windows(d_from, d_to, shift)`) dan pakai di semua calc.
- Selesai bila: tes "Malam 5 Des" berisi data 5 Des 22:00 sampai 6 Des pagi, dan angkanya sama dengan Handover/Insight.

**F2 ✔ Waktu on-hold dikurangkan dari jam kerja (Tinggi)**
- Lokasi: `backend/app/calc/sla.py:110-122` (`used_hours`, `due_at`).
- Masalah: `onhold_h` dari ManageEngine adalah waktu jam dinding, tapi untuk teknisi dengan kalender jam kantor (EOS/IT Care) nilainya dikurangkan dari jam kerja dan ditambahkan ke deadline sebagai jam kerja.
- Contoh: on-hold 16 jam semalaman memotong 16 jam kerja (sekitar 2 hari kerja). Tiket terlihat masih dalam SLA padahal tidak.
- Perbaikan: idealnya kurangi irisan antara interval on-hold dan jam kerja. Kalau interval on-hold tidak tersedia dari API (hanya totalnya), pilih aturan yang disepakati pemilik, misalnya mengonversi total on-hold dengan rasio jam kerja per hari. **Tanyakan aturan bisnisnya ke pemilik.**

**F3 Countdown SLA tidak konsisten dengan Service Desk (Sedang)**
- Lokasi: `backend/app/routers/ops.py` sekitar baris 198 dan 209 (`sla_risk`).
- Masalah: tiket tanpa target SLA diberi default 24 jam atau target "medium", sehingga bisa tampil merah "breach". Di `calc/servicedesk.derive` tiket yang sama berstatus `"none"` (tidak dinilai).
- Perbaikan: pakai satu aturan dari `calc/sla.py` untuk keduanya. Tiket tanpa target ditampilkan terpisah ("tanpa target").

**F4 ✔ Jadwal laporan rapuh (Tinggi untuk fase 3)**
- Lokasi: `backend/app/routers/ops.py:395-470`.
- Masalah:
  - Jadwal hanya cocok di menit yang persis (`hhmm == run_time`, baris 449–455) dan tidak ada catch-up. Kalau worker restart atau tick sebelumnya masih berjalan, laporan hari itu hilang.
  - ✔ Frekuensi `shift` memakai scope `"24h"` (baris 405), bukan jendela shift yang baru selesai.
  - Periode `d_from` meleset: daily mencakup kemarin plus hari ini sebagian, weekly 8 hari, monthly 31 hari.
  - `day_of_month=31` tidak pernah jalan di bulan pendek.
  - Tidak ada lock. Kalau `ITOC_RUN_SCHEDULER=true` juga aktif di proses API, laporan terkirim ganda.
  - Hanya `last_status` yang disimpan, tanpa riwayat per run.
- Perbaikan: lihat bagian 4.6.

**F5 ✔ Inventaris Zabbix bisa terhapus semua (Sedang)**
- Lokasi: `backend/app/ingest/zabbix.py:304`.
- Masalah: bila `host.get` mengembalikan daftar kosong (misalnya izin token berubah), `db.query(ZbxHost).delete()` menghapus seluruh inventaris.
- Perbaikan: pakai pengaman yang sama dengan event (tolak bila lebih dari 50% hilang atau daftar kosong padahal sebelumnya ada isi), lalu catat sebagai error sinkron.

**F6 ✔ Notifikasi sinkron gagal tanpa throttle (Sedang)**
- Lokasi: `backend/app/jobs.py:53` (`notify.fire("sync_failed")`). Retry berhenti setelah 3 kali (`jobs.py:21-27`).
- Masalah: Zabbix yang mati 1 jam menghasilkan sekitar 12 pesan WA/Telegram.
- Perbaikan: kirim hanya saat status berubah (sehat → gagal, gagal → pulih), plus pengingat paling sering setiap N jam.

**F7 Advisory lock lepas di tengah proses (perlu verifikasi)**
- Lokasi: `backend/app/ingest/milestone.py:160,166`, `backend/app/insight.py:1222`.
- Masalah: `pg_try_advisory_xact_lock` lepas saat `commit()`/`rollback()` di tengah proses, sehingga sinkron atau insight bisa berjalan ganda.

**F8 XDR memuat semua alert setiap render (Sedang, performa)**
- Lokasi: `backend/app/calc/xdr.py:37` dan `:40`.
- Masalah: seluruh backlog dimuat, termasuk JSON `raw`. Status "stale" dihitung dari `max(fetched_at)`, jadi periode sepi tampil "stale" walau sinkron sehat.

**F9 Availability Devices bias (Rendah–Sedang)**
- Lokasi: `backend/app/calc/devices.py:141`, `:210`.
- Masalah: downtime host yang sudah dihapus tetap dihitung, sedangkan penyebutnya hanya host aktif saat ini.

**F10 Kejadian NOC lintas shift hilang (Sedang)**
- Lokasi: `backend/app/calc/network.py:137`.
- Masalah: event hanya masuk bila jam mulainya ada di shift terpilih. Outage yang mulai di shift sebelumnya dan berlanjut tidak tercatat. Perbaiki bersama F1 dengan logika irisan interval.

**F11 Sinkron ManageEngine berat dan bisa menghapus tiket (perlu verifikasi)**
- Lokasi: `backend/app/ingest/manageengine.py:140`, `:149`.
- Masalah: semua ID di-enumerasi tiap 15 menit, lalu tiket lokal yang tidak ada di daftar dihapus. Bila daftar SDP terfilter oleh izin, tiket sah ikut terhapus.

**F12 Backup ditampung penuh di RAM (Rendah)**
- Lokasi: `backend/app/routers/system.py:34`.
- Masalah: `pg_dump` lewat `capture_output`, sehingga ada risiko kehabisan memori atau timeout pada database besar.

**F13 Tabel histori tanpa retensi (Rendah, jangka panjang)**
- Tabel yang tidak pernah dipangkas: `prtg_hourly`, `zbx_event`, `xdr_alert` (+raw), `sync_log`, `audit_log`, `insight`, `soc_*`.

### 3.2 Keamanan

Tidak ada temuan Critical.

| ID | Tingkat | Temuan | Lokasi | Perbaikan |
|---|---|---|---|---|
| S1 ✔ | **High** | Restore menjalankan file `.sql` upload dengan `psql -f`. Meta-command `\!` dan `COPY ... PROGRAM` ikut jalan, sehingga Super Admin (atau sesi curian) bisa mendapat shell, membaca `ITOC_JWT_SECRET`/`ITOC_SECRET_KEY`, memalsukan token, dan membuka kredensial konektor | `routers/system.py:60-92` | Ganti ke `pg_dump -Fc` + `pg_restore`, tolak format plain, dan jalankan restore dengan role non-superuser |
| S2 ✔ | Medium | Formula injection di xlsx: string dari sumber eksternal (judul tiket, hostname, SSID) yang diawali `=` jadi rumus | `report_export.py:151` (`put`) dan sheet data grafik | Untuk string yang diawali `= + - @ \t \r`, tambahkan awalan `'` atau set `data_type="s"`. **Wajib sebelum fase 3** |
| S3 ✔ | Medium | Batasan lokasi user tidak dicek di aksi Insight (ack/dismiss/reopen/to-handover), penutupan Handover, dan detail XDR | `routers/insight.py:15-22`, `routers/dashboard.py:144`, `routers/dashboard.py:103-111` | Ikuti pola `_insight_scope` di `routers/ops.py:93-98` |
| S4 | Medium | Tab Jadwal mengirim handover dan tiket terbuka semua cabang ke user scope `own`/`ho` | `views.py:226-229` | Terapkan filter `st` seperti tab serahterima. **Tanyakan ke pemilik apakah disengaja untuk ITOC** |
| S5 ✔ | Medium | SSO: id_token tidak diverifikasi (`verify_signature: False`), tanpa nonce/aud/iss, dan `email_verified` boleh kosong | `routers/sso.py:151`, `:180-182` | Verifikasi lewat JWKS, wajibkan `email_verified is True`, dan wajibkan `allowed_domains` saat SSO aktif. Relevan hanya bila SSO dipakai |
| S6 ✔ | Medium | `/api/config` mengirim data semua personel termasuk nomor HP ke semua role | `routers/dashboard.py:62`, `store.py:85` | Kirim hanya bila `can_see(user,"jadwal")`, atau buang `phone` |
| S7 | Medium | `DB_PASSWORD` di `.env` masih nilai contoh, dan `ITOC_ENV=production` belum diset. Compose punya fallback `:-itoc` | `docker-compose.yml:7,18,46,61` | Pakai `${DB_PASSWORD:?wajib}`, set `ITOC_ENV`, dan tambahkan nilai contoh ke cek `secaudit.py:230`. Ini konfigurasi server, **pemilik yang mengubah `.env`** |
| S8 | Low | Logout tidak mencabut JWT (berlaku sampai 12 jam) | `routers/auth.py:85-88` | Kolom `token_version` per user |
| S9 | Low | `must_change_pw` hanya ditegakkan di frontend | `security.py:102-119` | Tolak semua endpoint kecuali ganti password dan `/auth/me` |
| S10 | Low | Lockout per akun bisa dipakai untuk mengunci admin | `routers/auth.py:26,34` | Backoff bertahap |
| S11 | Low | Kunci rate limit diambil dari header `X-API-Key` yang dikirim klien, sehingga bisa dielakkan di `/api/share/{token}` | `security.py:65` | Pakai IP untuk request tanpa login |
| S12 | Low | SSRF/DNS rebinding di netguard. `data_source.config.base_url` bisa diubah lewat CRUD generik tanpa `check_url` | `netguard.py:18-24`, `routers/admin.py:104-111` | Keluarkan `data_source` dari master yang bisa ditulis bebas |
| S13 | Low | URL webhook berisi token bisa bocor ke `last_status` lewat pesan error httpx | `notify.py:30,74` | Simpan kode status saja |
| S14 | Low | Sanitasi SVG branding berbasis regex | `routers/admin.py:309-313` | Tolak SVG atau sanitasi dengan parser |
| S15 | Low | Disconnect WiFi tanpa batasan lokasi | `routers/wifi.py:212-221` | Cek lokasi user |
| S16 | Low | `forwarded-allow-ips='*'` | `docker-compose.yml:28` | Isi IP proxy |
| S17 | Low | Backup `pre-restore-*.sql` dan unduhan backup tidak dienkripsi | `routers/system.py:76-77` | Enkripsi dengan `age` seperti backup terjadwal |

Yang sudah baik dan **jangan sampai rusak**:
- Cookie HttpOnly + SameSite=Strict + Secure, dan header `X-Requested-With` wajib untuk request non-GET.
- CSP ketat tanpa `unsafe-inline` untuk script, dan helper `esc()` di `frontend/core.js:5` dipakai konsisten.
- JWT dengan algoritma dipatok dan sidik jari password `pv`. Password di-hash dengan bcrypt.
- Vault Fernet dengan rotasi kunci. Kredensial tidak pernah dikirim ke UI.
- Semua `text()` SQL diparameterisasi. `subprocess` memakai list argumen.
- Token share link 256-bit, disimpan sebagai hash, kedaluwarsa maksimal 72 jam.
- Container berjalan non-root, dan port DB/API hanya terikat ke `127.0.0.1`.

### 3.3 Kesehatan kode

- **Tidak ada tes dan tidak ada CI.** Fase 0: tambahkan `pytest` dengan tes murni (tanpa DB) untuk `timeutil` (shift, `duty_date`, rotasi), `calc/sla.py`, dan helper jendela shift baru. Tes yang butuh DB bisa menyusul.
- File besar dengan baris padat (`report.py`, `insight.py`, `report_export.py`, `frontend/main.js`). Ikuti gaya yang ada, jangan reformat massal.
- Logika yang terduplikasi:
  - Penentuan lokasi (`_alias_map`, `site_resolver`, `loc_of`).
  - Aturan SLA (`ops.sla_risk` dan `calc/sla`).
  - Pola `stale` yang disalin di 6 modul calc.
- Prinsip proyek (README): **konfigurasi ada di database, bukan di kode**. Parameter baru masuk `backend/seed/defaults.json` dan tabel `parameter`, sedangkan perubahan skema lewat migrasi Alembic berikutnya (`backend/migrations/versions/0096_...`).
- Folder kosong `certs;C` di root adalah artefak perintah Windows dan aman dihapus.

---

## 4. Spesifikasi fitur: Shift Report diperkaya

### 4.1 Kondisi sekarang (titik awal)

- Teks summary dibuat oleh `shift_summary()` dan `_summary()` di `backend/app/insight.py:1105-1210`.
  - Isinya berbahasa Indonesia dan ramah WhatsApp (template `TXT["id"]`, `insight.py:681`).
  - Dipotong bertahap mengikuti batas karakter (`LEVELS`, `insight.py:1102`).
- Jendela waktu ditentukan `_window()` (`insight.py:724`): `duty`, `24h`, `day`, `half1/2`, `s<no>` (per shift), `7d`, `30d`, `month`, `range:`. Semua sudah benar memakai tanggal tugas.
- Jenis summary (`SUMMARY_KINDS`): `full`, `noc`, `soc`, `eos`, `cctv`, `wifi`, `device`, `link`, `isp`.
- Isi `full`:
  - Header (shift, team, tanggal) dan status NOC/SOC.
  - Tiket dan pending case dari Handover.
  - Monitoring: link PRTG, ISP Zabbix, WiFi, dan perangkat.
  - NDR, XDR, temuan otomatis, dan link ke TERA.
- Cara mengaksesnya:
  - UI: tab "Shift summary" di `frontend/insight.js:80-90` (salin teks dan catatan tambahan).
  - API: `GET /api/insights/summary` (`routers/insight.py:121`).
  - Chat command: `backend/app/commands.py`.
  - Laporan terjadwal: `routers/ops.py:395`.
- Laporan terjadwal saat ini:
  - Jenis `shift_summary` hanya mengirim teks, **tanpa lampiran**.
  - Lampiran PDF/xlsx hanya ada untuk jenis report lain, lewat `REP.build` (`report.py:1015`) dan `EXP.to_pdf`/`to_xlsx` (`report_export.py:653`, `:96`).
  - Webhook (`notify.py:18-31`) hanya mengirim JSON teks. WhatsApp/Telegram belum bisa menerima file.

### 4.2 Arsitektur yang diusulkan

Satu builder data, beberapa renderer, sehingga angka di semua saluran pasti sama:

```
shift_report_model(db, cfg, scope, day, kind, site, audience)   -> dict terstruktur (sections, kpis, tables, charts)
   ├─ render_text_wa(model, max_chars)     -> teks WhatsApp/Telegram (pengganti _summary, format tetap kompatibel)
   ├─ render_email(model)                  -> teks/HTML email singkat + lampiran
   ├─ to_pdf(model)  (report_export)       -> PDF 1–2 halaman (manajemen) atau lengkap (tim shift)
   ├─ to_xlsx(model) (report_export)       -> lampiran detail (daftar tiket, perangkat down, alert, timeline)
   └─ chart_png(model)                     -> gambar ringkasan untuk WA/Telegram (bila gateway mendukung)
```

- Model sebaiknya memakai bentuk yang sama dengan model `report.build()` (cards/kpi, tabel, chart). Dengan begitu `to_pdf`/`to_xlsx` bisa dipakai ulang tanpa menulis renderer baru.
- `shift_summary()` tetap ada dengan signature yang sama. Chat command, API, dan UI lama tidak boleh rusak.

### 4.3 Dua versi pembaca (`audience`)

| | Tim shift (`ops`) | Manajemen (`mgmt`) |
|---|---|---|
| Tujuan | Serah terima dan tindak lanjut | Gambaran kesehatan layanan dan tren |
| Panjang | Detail, semua item terbuka | 1 halaman PDF / pesan WA pendek |
| Isi utama | Carry-over, timeline, daftar tiket/perangkat, tindakan | KPI vs target, perbandingan, 3–5 sorotan, risiko |
| Lampiran | xlsx detail + PDF lengkap | PDF ringkas (+ gambar KPI untuk WA) |

### 4.4 Bagian baru (diskusikan prioritasnya dengan pemilik)

1. **KPI dengan target dan status:** SLA tiket, availability link/ISP, perangkat online, dan alert keamanan. Formatnya sama dengan Report: `_kpi(..., target=, status=)` di `report.py:54`.
2. **Perbandingan:** dibandingkan shift yang sama kemarin dan rata-rata 7 hari tugas terakhir (▲▼ dan persen).
3. **Timeline kejadian shift:** kejadian yang **beririsan** dengan jendela shift (bukan hanya yang mulai di dalamnya, lihat F10), berisi mulai, pulih/masih berjalan, durasi, dan lokasi. Sumbernya Zabbix event, PRTG down, Uptime Kuma, dan Major Incident beserta update-nya (`MajorIncident`/`IncidentUpdate`, `models.py:678-702`).
4. **Carry-over ke shift berikutnya:**
   - Tiket yang mendekati breach (pakai aturan SLA yang sudah diperbaiki di F2/F3).
   - Perangkat dan link yang masih down.
   - Alert yang belum di-ack.
   - Handover yang masih terbuka beserta `next_action`.
5. **Tindakan yang sudah dilakukan:** dari `IncidentUpdate` (kind `mitigation`/`resolved`) dan Handover yang ditutup (`close_note`).
6. **Lokasi paling bermasalah:** top 5 dari `site_health()` (`insight.py:621`) untuk shift tersebut.
7. **Tiket breach beserta penyebab:** teknisi, kategori, dan durasi.
8. **Catatan operator:** sudah ada di UI (`sumNote`), perlu ikut tersimpan dan ikut ke PDF/email.

Semua label masuk `TXT["id"]` atau parameter DB, tidak di-hardcode di renderer.

### 4.5 Lampiran (opsi A, otomatis)

| Lampiran | Isi | Saluran |
|---|---|---|
| PDF ringkas (mgmt) | 1 halaman: KPI, perbandingan, sorotan, risiko | Email; WA/Telegram bila gateway mendukung dokumen |
| PDF lengkap (ops) | Semua bagian + tabel | Email, unduh dari UI |
| xlsx detail | Sheet: tiket, tiket breach, perangkat/link down, timeline, alert, handover. **Wajib memakai sanitasi S2** | Email, unduh dari UI |
| PNG kartu KPI | Gambar ringkas untuk chat | WA/Telegram bila gateway mendukung |

Catatan teknis:
- `notify.post()` sekarang hanya mengirim JSON. Untuk file:
  - Telegram mendukung `sendDocument`/`sendPhoto` (multipart).
  - WhatsApp bergantung pada gateway yang dipakai pemilik. **Tanyakan gateway apa dan apakah API-nya menerima file atau URL file.**
  - Alternatif aman: kirim **link share** yang sudah ada (`routers/share.py`, token kedaluwarsa maksimal 72 jam) ke file PDF/xlsx, sehingga file tidak perlu diunggah ke gateway.
- PNG: perlu renderer gambar di server (misalnya matplotlib atau Pillow). Cek `backend/requirements.txt` dulu. Kalau belum ada, diskusikan penambahan dependensi.
- Email sudah mendukung lampiran (`mailer.send(..., attachments)`, `mailer.py:13`).

### 4.6 Perbaikan scheduler (bagian dari fase 3)

- Frekuensi `shift` memakai jendela shift yang **baru selesai**, yaitu `scope="s<no>"` dengan `day` = tanggal tugas shift itu, bukan `"24h"`. Daily memakai `scope="duty"` dari hari tugas kemarin.
- Tambahkan kolom (migrasi baru) pada `report_schedule`: `audience` (`ops`/`mgmt`), `attach` (daftar lampiran), dan `kind`.
- Ganti logika "menit persis" dengan "sudah jatuh tempo dan belum terkirim untuk periode ini". Simpan `last_period_key` dan buat **tabel riwayat run** (waktu, periode, status, saluran, error) sebagai dasar idempotensi dan audit.
- Jalankan di bawah advisory lock **sesi** (bukan xact) agar tidak terkirim ganda saat ada lebih dari satu scheduler.
- Clamp `day_of_month` ke hari terakhir bulan.

### 4.7 UI

- Tab Shift summary (`frontend/insight.js`):
  - Pilihan audience.
  - Pratinjau teks WA.
  - Tombol unduh PDF/xlsx (pakai endpoint report yang ada atau endpoint baru di `routers/insight.py`).
  - Catatan operator yang tersimpan.
- Form laporan terjadwal (Operations/Admin): pilihan audience dan lampiran, plus riwayat run.
- Ikuti gaya komponen yang ada. Tidak ada redesign.

### 4.8 Pertanyaan terbuka (tanyakan ke pemilik sebelum implementasi)

1. Gateway WhatsApp yang dipakai apa, dan apakah bisa menerima file/gambar? Atau cukup link share?
2. Aturan bisnis on-hold untuk tiket jam kantor (F2).
3. Kapan laporan dikirim? Otomatis di akhir tiap shift (ops) dan sekali sehari untuk manajemen, atau jam lain?
4. Urutan prioritas bagian baru di 4.4. Mana yang wajib untuk versi pertama?
5. Apakah tab Jadwal sengaja menampilkan semua cabang untuk ITOC (S4)?
6. Siapa penerima email manajemen, dan apakah PDF manajemen perlu memakai template Pelindo (seperti pptx)?

### 4.9 Kriteria selesai fase 3

- Angka di teks WA, PDF, xlsx, dan dashboard untuk shift yang sama **identik**, dibuktikan dengan tes.
- Chat command dan `GET /api/insights/summary` yang lama tetap berfungsi, dan formatnya tetap ramah WA.
- Laporan terjadwal per shift tidak terlewat saat worker restart dan tidak terkirim ganda.
- xlsx lolos uji sel yang diawali `=`.
- Batasan lokasi user (`own`/`ho`) berlaku di semua bagian dan lampiran.

---

## 5. UI/UX: hanya yang urgent

Pemilik puas dengan tampilan sekarang. Zoom 75%, aksesibilitas, bahasa campur, dan redesign **ditunda**. Yang tetap disarankan karena menyangkut kebenaran informasi di ruang operasi:

**U1 Error API tampil sebagai "No data yet" (Tinggi)**
- Lokasi: `frontend/main.js:271`, `:279` (`empty(esc(e.message))`), `frontend/common.js:6` (judul selalu "No data yet"), dan widget yang gagal hanya `console.error` (`main.js:361`).
- Perbaikan: buat state error terpisah (ikon, pesan singkat, tombol "Coba lagi") dan bedakan dari state kosong. Tampilkan juga waktu sinkron terakhir bila datanya berasal dari sinkron lama.

**U2 Data basi tanpa tanda (Tinggi)**
- Lokasi: tidak ada refresh otomatis di luar Wall. Yang berjalan berkala hanya alert (`frontend/ops.js:51`) dan cek build (`main.js:893`).
- Perbaikan:
  - Refresh latar setiap 60–120 detik (berhenti saat tab tersembunyi, tanpa efek redup/kedip).
  - Stempel "Diperbarui HH:MM" di header halaman.
  - Interval disimpan sebagai parameter DB.

**U3 Wall/TV (Sedang, opsional)**
- Lokasi: `main.js:186-191`, `:268`, `core.js:28`.
- Masalah: layar redup setiap refresh, keluar ke layar login saat sesi habis, dan status wall hilang setelah reload.
- Kerjakan hanya bila pemilik memakai layar dinding setiap hari.

Mockup referensi untuk U1/U2 ada di percakapan sesi audit: kartu error dengan tombol "Coba lagi" dan "Cek konektor", kartu kosong dengan aksi, dan stempel "Diperbarui 14:32 · otomatis 60 dtk" di header.

---

## 6. Checklist untuk agent berikutnya

- [ ] Pastikan perubahan belum di-commit di `report*.py` sudah ditangani pemilik.
- [ ] Konfirmasi fase yang akan dikerjakan dan jawab pertanyaan terbuka 4.8.
- [ ] Fase 0: pytest + tes shift/SLA.
- [ ] Fase 1: F1, F10, F2, F3, F4 (+ F5, F6 kecil).
- [ ] Fase 2: S1, S2, S3, S6 (+ S4 setelah dikonfirmasi; S7 oleh pemilik).
- [ ] Fase 3: bagian 4.
- [ ] Fase 4: U1, U2.
- [ ] Setiap perubahan konfigurasi: `defaults.json` + migrasi Alembic, bukan hardcode.
- [ ] Jangan commit `.env`, `backups/`, `certs/`.
