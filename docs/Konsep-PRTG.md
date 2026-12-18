# Konsep tampilan data PRTG

Di DEV, API PRTG mati sehingga tidak ada data baru. Tampilan PRTG **tidak dihapus**. Grafik dan angkanya muncul sendiri begitu data masuk, tanpa perlu mengubah kode.

## Yang tampil saat data tersedia

| Tempat | Isi |
|---|---|
| Overview dan Monitoring Wall | Gauge Link availability: nilai, target, insiden, downtime, cakupan data |
| Overview | Top 5 link berdasarkan downtime, downtime per hari |
| Network → ISP | SLA availability, link yang memenuhi SLA, downtime, cakupan, trafik, utilisasi |
| Management Summary | Kartu Network availability, dibandingkan periode sebelumnya |
| Skor kesehatan lokasi | Availability link 7 hari dari PRTG |
| Bagian bawah Monitoring Wall | Waktu data PRTG terakhir |
| Report | Bagian Network SLA |

## Saat data tidak ada untuk periode yang dipilih

- Gauge dan kartu Manajemen menampilkan "–" dengan keterangan menunggu data PRTG, dan tidak ikut masuk ke kalimat kesimpulan.
- Skor kesehatan lokasi memakai data ISP langsung dari Zabbix.
- Bila hanya sebagian periode yang berdata, angkanya tetap tampil bersama persentase **cakupan data**.

## Setelah diterapkan di PROD

1. Admin → Data Sources: pastikan sinkron PRTG berhasil.
2. Periksa waktu data PRTG di bagian bawah Monitoring Wall.
3. Buka Network → ISP dan periksa **Data coverage**. Link baru dinilai terhadap SLA bila cakupannya mencapai batas minimum (parameter `net.min_cov`, 90% saat dokumen ini ditulis).

## Sudah diuji

Perhitungan diuji di DEV dengan data lama yang masih lengkap (16 Oktober sampai 14 November): cakupan 100%, 49 link dinilai (44 memenuhi, 5 tidak). Untuk 17 sampai 29 November, yang tidak punya data, hasilnya "tidak ada nilai". Pengujian dengan API PRTG yang hidup belum dilakukan.
