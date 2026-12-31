# Panduan SSO (konsep dan cara mengaktifkan)

**Status:** fiturnya sudah ada di TERA tetapi **mati**. Selama belum diaktifkan, tidak ada yang berubah: login tetap memakai username atau email dan password.

Pengujian sejauh ini memakai penyedia identitas tiruan. SSO **belum pernah diuji dengan penyedia asli**, jadi lakukan uji coba dulu sebelum dipakai pengguna.

## 1. Konsep

SSO berarti pengguna masuk ke TERA memakai akun kantor. Password diperiksa oleh **penyedia identitas** (misalnya Microsoft Entra ID, Keycloak, Google Workspace, Okta, atau Portal SSO), bukan oleh TERA. Penyedia mana pun harus mendukung OpenID Connect (OIDC) dan **mengirim alamat email** pengguna.

```
1. Pengguna klik tombol SSO di halaman login TERA
2. TERA mengarahkan ke penyedia identitas
3. Pengguna login di sana
4. Penyedia mengembalikan pengguna ke TERA beserta alamat emailnya
5. TERA mencari akun dengan email yang sama, lalu membuka sesi sesuai role akun itu
```

Pembagian tugasnya:

| Hal | Diatur di |
|---|---|
| Siapa orangnya dan password SSO | Penyedia identitas |
| Menu, lokasi, dan hak akses | TERA (role pada akun) |
| Akun mana yang cocok | Email yang sama di keduanya |

## 2. Aturan yang berlaku

- Akun dicari lewat **email**. Nama sebelum `@` tidak dipakai, jadi `superadmin@domain-lain` tidak bisa masuk ke akun `superadmin`.
- id_token dari penyedia **diverifikasi**: tanda tangan dengan kunci publik penyedia (JWKS dari discovery), `iss` sama dengan issuer, `aud` sama dengan Client ID, belum kedaluwarsa, dan `nonce` cocok dengan permintaan login. Token tanpa tanda tangan yang sah ditolak (`invalid_token`).
- **Issuer URL wajib diisi** (discovery memberi `jwks_uri` dan `issuer`). Hanya mengisi Authorization/Token URL tidak cukup lagi.
- Login ditolak bila penyedia tidak mengirim email, atau email tidak bertanda `email_verified: true`. Klaim yang tidak dikirim dianggap belum terverifikasi, kecuali konfigurasi `email_verified_optional` = true (lihat bagian 4).
- **Allowed Email Domains wajib** saat SSO aktif. Tanpa daftar domain, SSO tidak bisa disimpan dalam keadaan aktif dan login SSO ditolak (`no_allowed_domains`).
- Email harus unik: satu email untuk satu akun.
- Akun yang dinonaktifkan di TERA tetap ditolak.
- Login password (username atau email) tetap berjalan, baik SSO hidup maupun mati.

## 3. Yang disiapkan sebelum mengaktifkan

1. **Email setiap akun.** Admin → Users. Akun yang masih bertanda **No email** tidak bisa memakai SSO.
2. **Alamat TERA.** Parameter `ui.public_url` menentukan alamat callback. Isinya harus alamat TERA yang benar-benar dibuka pengguna.
   - `https://tera.pelindomultiterminal.co.id` adalah alamat **PROD**. Di DEV, saat panduan ini ditulis, parameter ini masih berisi alamat PROD tersebut. Untuk menguji SSO di DEV, ganti dulu ke alamat DEV, kalau tidak pengguna akan dikembalikan ke PROD.
3. **Aplikasi di penyedia identitas.** Daftarkan TERA dengan:
   - jenis: aplikasi web, alur *Authorization Code* (TERA memakai PKCE);
   - Redirect URI: `<alamat TERA>/api/auth/sso/callback` (nilai persisnya tampil di halaman SSO TERA);
   - scope: `openid email profile`.
4. Catat **Issuer URL**, **Client ID**, dan **Client Secret** dari penyedia.

## 4. Cara mengaktifkan

Hanya Super Admin. Buka Admin → Access → SSO / Identity.

1. Isi nama tombol, Issuer URL, Client ID, dan Client Secret.
2. Isi **Allowed Email Domains** dengan domain kantor (wajib).
3. Biarkan **Auto-create local user** mati. Dengan begitu hanya akun yang sudah dibuat di TERA yang bisa masuk. Bila dihidupkan, siapa pun yang lolos di penyedia (dan domainnya diizinkan) mendapat akun baru dengan role default, jadi pilih role dengan hak paling sedikit.
4. Biarkan **Verify TLS Certificate** hidup. TERA mengandalkan koneksi TLS ke penyedia untuk mempercayai data identitas.
5. **Simpan dengan Enable masih mati**, lalu klik **Test OIDC Discovery**. Tombol ini hanya memastikan alamat penyedia terbaca, belum menguji login.
6. Centang **Enable SSO Sign-In**, simpan.
7. Uji di jendela privat dengan satu akun. Jangan tutup sesi Super Admin sebelum uji berhasil.

**Microsoft Entra ID:** pakai Issuer URL per tenant (`https://login.microsoftonline.com/<tenant-id>/v2.0`), bukan `common`/`organizations`, karena issuer di token harus sama persis. Entra biasanya tidak mengirim klaim `email_verified`; bila login selalu gagal dengan `email_unverified`, simpan `email_verified_optional: true` di konfigurasi SSO (belum ada di halaman admin; minta developer, atau kirim lewat PUT `/api/admin/sso`). Pilihan ini hanya aman bila email di tenant tidak bisa diatur sendiri oleh pengguna. `jwks_url` juga bisa diisi dengan cara yang sama bila discovery penyedia tidak memuat `jwks_uri`.

## 5. Mematikan kembali

Hapus centang **Enable SSO Sign-In** lalu simpan. Tombol SSO hilang dari halaman login. Konfigurasi tetap tersimpan.

Akun yang dibuat otomatis oleh SSO tidak punya password yang diketahui siapa pun. Bila SSO dimatikan, reset password akun itu di Admin → Users.

## 6. Bila login gagal

| Pesan atau kode di alamat | Artinya | Tindakan |
|---|---|---|
| `not_registered` | Tidak ada akun TERA dengan email itu | Isi atau perbaiki email akun |
| `no_email` | Penyedia tidak mengirim email | Aktifkan klaim email di penyedia |
| `email_unverified` | Email belum terverifikasi | Verifikasi di penyedia |
| `domain_denied` | Domain tidak ada di daftar yang diizinkan | Periksa Allowed Email Domains |
| `no_allowed_domains` | SSO aktif tapi Allowed Email Domains kosong | Isi domain kantor |
| `no_id_token`, `invalid_token` | Penyedia tidak mengirim id_token, atau tanda tangan/issuer/audience/nonce tidak cocok | Pastikan scope `openid`, Issuer URL benar (per tenant), jam server tepat; detail ada di log api |
| `inactive` | Akun TERA dinonaktifkan | Aktifkan di Admin → Users |
| `token_failed` | Penukaran token gagal | Periksa Client Secret, Redirect URI, dan sertifikat |
| `expired_state`, `invalid_state` | Sesi login SSO kedaluwarsa atau tidak cocok | Ulangi dari halaman login |

Login SSO yang berhasil, dan yang ditolak karena akun belum terdaftar, tercatat di audit log.
