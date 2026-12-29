# Woro-Woro

Woro-Woro adalah prototipe web responsif, mobile-first, untuk pusat informasi dan pelayanan lingkungan RT. Website ini melengkapi komunikasi cepat melalui WhatsApp, bukan menggantikannya.

## Peran dan use case

- **Warga**: satu akun mewakili satu keluarga/KK. Warga melihat pengumuman dan agenda, mengirim serta melacak pengaduan miliknya, mengikuti polling, menyampaikan aspirasi, dan melihat kontak darurat.
- **Admin RT / Pengurus**: mengelola akun warga, menerbitkan pengumuman, menindaklanjuti pengaduan dan riwayat status, membuat agenda dan polling, meninjau aspirasi, serta mengelola kontak darurat.

Menu dan dashboard berubah sesuai peran akun yang berhasil masuk. API adalah jalur komunikasi HTTP antara frontend dan backend Flask; datanya tetap dibaca/disimpan di SQLite lokal, bukan layanan API pihak ketiga. Database default berada di `instance/woroworo.sqlite3` dan SQLAlchemy menjadi ORM yang menjalankan query ke SQLite.

## Status implementasi

Backend Flask kini menyimpan data dalam SQLite dan menyediakan API untuk autentikasi, akun warga, pengaduan beserta riwayat status, pengumuman, agenda, polling, aspirasi, dan kontak darurat. Frontend telah menggunakan API untuk login, pengaduan, pengumuman, serta pembuatan/verifikasi akun warga; beberapa layar agenda, polling, aspirasi, dan kontak masih berupa demo dan belum tersambung ke API.

Kata sandi disimpan sebagai hash, sesi menggunakan cookie HttpOnly/SameSite, dan perubahan data API memerlukan token CSRF. Akun warga baru berstatus menunggu sampai disetujui admin. Data pengaduan warga dibatasi ke akun pemilik; hanya admin dapat melihat identitas pelapor dan mengubah status. Satu akun hanya dapat memilih satu kali per polling. Foto pengaduan JPG/PNG maksimum 5 MB disimpan di direktori privat dan tidak disajikan sebagai file publik.

perintah `seed-demo` membuat akun admin dan warga, lalu menyimpan salinan kredensial dalam `instance/demo_credentials.json` agar bisa ditampilkan di halaman login. File database, kredensial demo, dan lampiran lokal diabaikan oleh Git. Jangan membagikan folder `instance/` atau menggunakan akun demo di server publik.

Ini adalah fondasi backend awal, bukan klaim siap produksi. Sebelum digunakan dengan data nyata, siapkan HTTPS, kunci rahasia yang dikelola dengan aman, backup/pemulihan, kebijakan retensi, pemantauan, dan proses migrasi skema. Hak admin saat ini satu tingkat dan belum memiliki izin granular.

## Teknologi

- Python 3 dan Flask sebagai server aplikasi.
- Flask-SQLAlchemy dan SQLite untuk penyimpanan awal.
- HTML, CSS, dan JavaScript untuk prototipe antarmuka yang disajikan dari `public/`.

## Contoh 4 pilar PBO

Contoh penerapan ada di [app.py](./app.py):

- **Abstraksi**: `BasePageView` menetapkan kontrak `get()` yang wajib diisi oleh kelas turunannya.
- **Enkapsulasi**: `BasePageView` menyimpan lokasi direktori sebagai atribut privat `__public_dir` dan menyediakan helper `_serve_public_file()`.
- **Pewarisan**: `IndexPageView` dan `StaticFileView` mewarisi `BasePageView` — hubungan pewarisan: `BasePageView` → kedua kelas view tersebut.
- **Polimorfisme**: keduanya mengimplementasikan `get()` dengan perilaku berbeda; Flask memanggil implementasi sesuai view yang terhubung ke URL.

## Menjalankan aplikasi

Persyaratan: Python 3.10 atau lebih baru.

```powershell
cd D:\Woro-Woro
py -m venv .venv
.venv\Scripts\Activate.ps1
py -m pip install -r requirements.txt
$env:WOROWORO_SECRET_KEY = py -c "import secrets; print(secrets.token_hex(32))"
py -m flask --app app seed-demo
py app.py
```

Jika port 5000 sudah dipakai aplikasi lain, jalankan Woro-Woro pada port bebas seperti 5050:

```powershell
$env:WOROWORO_PORT = "5050"
py app.py
```

Untuk demo tugas kuliah, akun berikut dibuat oleh perintah `seed-demo` dan langsung aktif:

| Peran | Nama akun | Username | Kata sandi |
|---|---|---|---|
| Warga | Nadya | `nadya@gmail.com` | `qwerty` |
| RT/Pengurus | Lusono | `Lusono@gmail.com` | `12345678` |

Saat menjalankan `seed-demo`, masukkan kata sandi tersebut dua kali saat diminta: warga terlebih dahulu, lalu RT/Pengurus. Kredensial hanya contoh tugas kuliah; jangan gunakan di server publik. Salinan lokalnya ditampilkan di halaman login dan disimpan pada `instance/demo_credentials.json`, yang diabaikan Git.

Untuk membuat akun admin sendiri, gunakan `py -m flask --app app create-admin`; kata sandinya diminta secara interaktif. Kunci rahasia jangan disimpan di source control. Jangan jalankan Flask development server sebagai layanan internet publik.

Tes API backend dapat dijalankan dengan:

```powershell
py -m unittest -v
```

Variabel `WOROWORO_DATABASE_URL` dapat digunakan untuk menentukan URL database SQLAlchemy. Tanpa `WOROWORO_SECRET_KEY`, aplikasi menghasilkan kunci acak untuk pengembangan; sesi akan invalid setelah restart.

## API inti

- `POST /api/auth/login`, `GET /api/auth/session`, `POST /api/auth/logout`
- `GET|POST /api/complaints`, `PATCH /api/complaints/<ticket>`, `GET /api/complaints/<ticket>/photo`
- `GET|POST|PATCH /api/announcements`, `GET|POST /api/agenda`
- `GET|POST /api/polls`, `POST /api/polls/<id>/votes`
- `GET|POST /api/suggestions`, `GET|POST /api/contacts`, `PATCH /api/contacts/<id>/verify`
- `GET|POST /api/admin/users`, `PATCH /api/admin/users/<id>/verify`

Semua endpoint data memerlukan sesi aktif; mutasi memerlukan header `X-CSRF-Token` dari `GET /api/auth/session` atau respons login. Endpoint admin memeriksa peran di server.

## Struktur utama

```text
public/
  assets/
  index.html
  styles.css
  app.js
app.py
test_app.py
requirements.txt
README.md
```
