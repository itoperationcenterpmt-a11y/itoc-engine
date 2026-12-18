# Masukan data dashboard TERA

> **Pembaruan 29 November:** PRTG diabaikan dulu (API mati, lihat Konsep-PRTG.md). Tiket 0 menit diputuskan **tidak melanggar SLA tetapi dicatat sebagai anomali** (rumus memang sudah begitu; 31 dari 289 tidak punya target SLA sehingga tidak dinilai). Halaman Management Summary, tren SLA mingguan, dan rotasi wall 25 detik sudah diterapkan di DEV.
>
> **Dua cara membaca tren SLA:** grafik mingguan menghitung tiket menurut minggu **dibuat** (sama dengan angka utama). Temuan di Insights menghitung menurut minggu **ditutup**, sehingga turun saat banyak tiket lama ditutup. Sebutkan dasar hitungannya saat menyajikan angka.

Berdasarkan data di **DEV** pada 29 November 2026, periode 30 hari. Angka di PROD bisa berbeda. Usulan di sini **belum diterapkan**, kecuali yang diberi tanda "sudah".

## A. Periksa dulu sebelum tampil di Monitoring Wall

| # | Temuan | Risiko bila ditanya manajemen | Tindakan |
|---|---|---|---|
| 1 | Sinkron PRTG gagal dengan `401 Unauthorized` (71 dari 71 percobaan dalam 3 hari). Data per jam berhenti 15 November. | Link availability 99,93% hanya mewakili data yang ada (cakupan 53%), bukan 30 hari penuh. Seluruh 49 link belum bisa dinilai terhadap SLA. | Periksa user dan passhash PRTG. **Cek hal yang sama di PROD.** |
| 2 | Gauge CCTV 91,7% adalah server yang berhasil sinkron (11 dari 12), bukan kamera. | Dikira 91,7% kamera menyala. | **Sudah:** judul menjadi "CCTV Server Sync". |
| 3 | 308 dari 1.204 kamera tidak punya status (tidak cocok dengan host Zabbix). | Online + offline tidak sama dengan total. Dari seluruh kamera, yang terbukti online hanya 66,9%; dari yang terpantau 89,8%. | **Sudah:** "No status 308" ditampilkan. Berikutnya: cocokkan IP atau nama kamera dengan Zabbix. |
| 4 | Skor kesehatan lokasi menganggap link tanpa data PRTG sebagai 100%. | Lokasi tampak lebih sehat daripada yang diketahui. | **Sudah:** memakai data ISP langsung dari Zabbix bila PRTG kosong. |
| 5 | Teks "devices down (CCTV and Gate System)" padahal mencakup Network dan Operasional. | Salah membaca asal masalah. | **Sudah:** rincian per kategori. |

## B. Definisi yang perlu diputuskan

Rumus di bawah **tidak diubah**. Tetapkan definisinya, tulis di Admin → Formula, lalu pakai yang sama di semua halaman.

1. **Device availability (80,6%)** dihitung dari online dibagi (online + down). Sebanyak 187 perangkat "interface issue" tidak ikut dihitung. Bila dianggap online, hasilnya 82,6%. Di sisi ISP, status yang sama justru dihitung **online** (44 dari 54 link berstatus itu). Dua halaman memakai aturan berbeda.
2. **Perangkat down kronis.** 163 dari 313 sudah down lebih dari 30 hari. Tanpa mereka angkanya 89,7%. Jangan mengganti angka utama dengan ini. Tampilkan keduanya sebagai dua pekerjaan: *gangguan baru* (operasional) dan *tunggakan kronis* (perbaikan, penggantian, atau dikeluarkan dari monitoring lewat keputusan resmi).
3. **Kamera "online"** (805) mencakup 68 kamera berstatus maintenance, disabled, atau interface issue. Yang berstatus up 737.

## C. Agar lebih bermanfaat bagi manajemen

Prinsipnya: tiap angka menjawab **membaik atau memburuk**, **di mana**, dan **apa tindak lanjutnya**.

| Usulan | Contoh dari data sekarang | Nilainya |
|---|---|---|
| Security ditampilkan sebagai hasil perlindungan | Critical: 50.562 event, 100% diblokir. Critical + High: 90,8% diblokir. Sisanya 13.448 alert-only, semuanya High. | Lebih adil daripada hanya "13.448 tidak diblokir", dan tindak lanjutnya jelas |
| Tren dibanding periode sebelumnya di empat gauge | Ticket SLA 82,4% (target 85%) disertai naik atau turun | Menunjukkan arah, bukan hanya posisi |
| Tren tunggakan kronis per bulan | 163 perangkat | Bukti kemajuan perbaikan |
| SLA tiket yang meleset per kategori dan lokasi | 193 tiket meleset | Menunjuk penyebab terbesar |
| Umur alert XDR tertua | 15 critical/high terbuka (semua periode), 2 terbuka dari periode ini | Memisahkan tunggakan dari kejadian baru |
| MTTR dan jumlah gangguan ISP per provider | 54 insiden, 13,3 jam downtime | Bahan evaluasi provider |

## D. Kerapian data

- 12 kode lokasi Zabbix belum dipetakan (Admin → Data Sources → Mapping). 39 perangkat tidak masuk lokasi resmi.
- Uptime Kuma nonaktif, jadi halaman Web Availability kosong. Aktifkan atau sembunyikan menunya.
- Nama kategori bercampur bahasa ("OPERASIONAL"), dan ada dua menu "Network".
- Tulisan "1 data sources are failing" perlu diperbaiki.

## E. Aturan untuk Monitoring Wall

1. Satu angka tampil satu kali.
2. Warna selalu disertai ikon atau teks.
3. Waktu data terakhir tiap sumber terlihat.
4. Waktu per slide 20–30 detik. Di DEV nilainya 5 detik, terlalu cepat untuk dibaca. Ubah di Admin → Parameter → `ui.wall_slide_sec`.
5. Jangan tampilkan nama atau nomor pribadi bila layar terlihat tamu. Layar wall Overview saat ini menampilkan nama petugas jaga.
