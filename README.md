# JejakKBM

Sistem jurnal Kegiatan Belajar Mengajar (KBM) digital.

## Status proyek

Backend FastAPI dan database SQLite sudah tersedia. GUI aplikasi dibuat menggunakan Python + Flet dan berkomunikasi dengan backend melalui HTTP API.

## Identitas akun

- Admin login menggunakan username.
- Guru login menggunakan satu identitas yang disimpan sama sebagai username dan kode guru.
- Akun kelas login menggunakan nama kelas; nama yang tampil pada pengelolaan akun selalu mengikuti nama kelas (contoh: `XI TKJ 2`). Username teknis akun kelas tetap dibuat otomatis oleh backend dan tidak ditampilkan sebagai nama akun.

## Teknologi

- Python 3.14
- Flet untuk GUI Python
- FastAPI dan Uvicorn untuk backend API
- HTTPX untuk mengirim request dari GUI ke backend
- SQLite untuk database lokal
- SQLAlchemy untuk menghubungkan backend Python dengan database
- tzdata untuk zona waktu IANA `Asia/Jakarta` di Windows
- openpyxl dan ReportLab untuk ekspor Excel/PDF
- pytest untuk pengujian

## Persiapan Windows (PowerShell)

Jalankan dari folder utama proyek:

```powershell
py -3.14 -m venv .venv
& ".\.venv\Scripts\python.exe" -m pip install -r requirements-dev.txt
```

Jika environment sudah pernah dibuat, tidak perlu membuatnya lagi. **Aktivasi virtual environment tidak wajib**. Gunakan interpreter proyek secara langsung melalui `& ".\.venv\Scripts\python.exe"` agar PowerShell Execution Policy tidak menghalangi `Activate.ps1` dan perintah selalu memakai dependency proyek.

## Build aplikasi Windows (EXE)

Build desktop menggunakan Flet + PyInstaller. Backend FastAPI dijalankan otomatis di loopback saat aplikasi dibuka; pengguna tidak perlu menyalakan server lewat terminal.

```powershell
& ".\.venv\Scripts\python.exe" -m pip install -r requirements-dev.txt
powershell -NoProfile -ExecutionPolicy Bypass -File .\build_windows.ps1
```

Hasil build berada di `dist/JejakKBM/JejakKBM.exe`. **Distribusikan seluruh folder `dist/JejakKBM`, bukan EXE sendirian**, karena file runtime pendamping berada di folder `_internal`.

Saat dijalankan, aplikasi:
- Menjalankan API lokal pada alamat loopback dan port yang dipilih otomatis.
- Menyimpan database, secret token, dan log di `%LOCALAPPDATA%\JejakKBM`.
- Menyalin database proyek lama ke lokasi data pengguna hanya jika database tujuan belum ada; database sumber tidak dihapus atau ditimpa.
- Membuat tabel yang belum ada dan menambahkan kolom autentikasi serta cutoff jurnal (`submitted_at`, `is_late`) secara aditif tanpa menghapus data historis.

Log startup tersedia di `%LOCALAPPDATA%\JejakKBM\launcher.log`. Backup database tetap disarankan sebelum mengganti versi aplikasi.

## Menyiapkan database
Untuk mode pengembangan dari source, database berada di `jejak_kbm.db` pada folder utama proyek. Untuk EXE Windows, database aktif berada di `%LOCALAPPDATA%\JejakKBM\jejak_kbm.db`. Kedua mode tidak memakai file database di dalam `backend/`. Jangan mengedit database langsung saat aplikasi berjalan; gunakan fitur aplikasi atau utilitas backup/restore.

```powershell
& ".\.venv\Scripts\python.exe" backend/create_db.py
```

Perintah tersebut membuat file database mode pengembangan dan tabel yang belum tersedia. Skrip ini tidak boleh digunakan untuk menghapus atau membersihkan data historis. Untuk EXE, database pengguna berada di `%LOCALAPPDATA%\JejakKBM`. Jangan mengedit record saat aplikasi berjalan; buat backup sebelum melakukan pemeriksaan atau perubahan database langsung.

## Mengisi data contoh (opsional)

Setelah database disiapkan, jalankan:

```powershell
& ".\.venv\Scripts\python.exe" backend/seed_demo.py
```

Skrip ini merupakan fixture pengembangan lama untuk membuat akun, kelas, profil guru, satu record siswa bernama, mata pelajaran, jadwal, dan penugasan piket. Skrip ini tidak menyiapkan seluruh alur absensi anonim terbaru dan akun yang dibuat belum memiliki password. Jangan jalankan pada database sekolah atau database EXE yang berisi data nyata. Untuk pengujian aplikasi saat ini, gunakan database latihan terpisah dan buat akun melalui setup awal aplikasi.

## Menjalankan API

```powershell
& ".\.venv\Scripts\python.exe" -m uvicorn app.main:app --app-dir backend --reload
```

Dokumentasi API tersedia di http://127.0.0.1:8000/docs.

## Endpoint yang tersedia

| Method | Alamat | Fungsi |
|---|---|---|
| GET | /health | Memeriksa API |
| POST | /auth/bootstrap | Membuat admin pertama |
| POST | /auth/login | Login dan memperoleh token |
| GET | /auth/me | Melihat akun yang sedang login |
| POST | /auth/change-password | Mengubah password akun sendiri |
| POST | /auth/logout | Membatalkan token saat ini |
| PUT | /users/{user_id}/password | Admin menetapkan password akun |
| GET | /audit-logs | Admin melihat riwayat tindakan penting |
| POST | /users | Menambah pengguna |
| GET | /users | Melihat pengguna |
| DELETE | /users/{user_id} | Menghapus akun secara permanen jika tidak terikat riwayat jurnal/absensi |
| POST | /classes | Menambah kelas |
| GET | /classes | Melihat kelas |
| GET | /classes/{class_id}/schedule-week | Melihat jadwal mingguan kelas |
| PUT | /classes/{class_id}/schedule-week | Menyimpan seluruh draft jadwal mingguan kelas secara atomik |
| GET | /classes/{class_id}/daily-schedule | Melihat jadwal dan status jurnal harian kelas |
| PUT | /classes/{class_id}/officer/{user_id} | Menetapkan petugas jurnal utama |
| GET | /classes/{class_id}/officer | Melihat petugas jurnal utama kelas |
| POST | /classes/{class_id}/schedule-slots | Menambahkan slot jadwal kelas |
| GET | /classes/{class_id}/schedule-slots | Melihat slot jadwal kelas (opsional filter `?day=Monday`) |
| PUT | /schedule-slots/{slot_id} | Mengubah slot jadwal |
| PUT | /schedule-slots/{slot_id}/teacher/{teacher_id} | Menetapkan atau mengganti guru pengajar |
| GET | /schedule-slots/{slot_id}/teacher | Melihat guru pengajar slot |
| DELETE | /schedule-slots/{slot_id}/teacher | Menghapus penugasan guru |
| DELETE | /schedule-slots/{slot_id} | Menghapus slot jadwal |
| POST | /subjects | Menambahkan mata pelajaran |
| GET | /subjects | Melihat daftar mata pelajaran |
| POST | /journals | Membuat jurnal harian kelas (idempotent) |
| POST | /journals/{journal_id}/sessions | Guru mencatat sesi pembelajaran dan JP yang digabung |
| POST | /journals/{journal_id}/class-sessions/batch | Akun kelas mengisi materi beberapa JP sekaligus; mapel/guru diambil dari jadwal |
| GET | /journals/{journal_id}/sessions | Melihat sesi pembelajaran dalam jurnal |
| GET | /journal-sessions/{session_id} | Melihat detail satu sesi yang sudah terkunci |
| PUT | /journal-sessions/{session_id} | Admin mengoreksi materi/waktu sesi saat jurnal masih Draft |
| POST | /journal-sessions/{session_id}/class-attendance | Guru atau akun kelas mengonfirmasi absensi anonim per JP |
| GET | /journal-sessions/{session_id}/class-attendance | Melihat absensi anonim dalam satu sesi |
| PUT | /class-attendance/{record_id} | Admin mengoreksi satu catatan absensi pada jurnal Draft |
| POST | /journal-sessions/{session_id}/attendance | Mengisi absensi siswa bernama pada alur kompatibilitas lama |
| GET | /journal-sessions/{session_id}/attendance | Melihat absensi siswa bernama pada alur lama |
| GET | /journals | Melihat jurnal (filter `class_id` atau `journal_date`) |
| GET | /journals/{journal_id} | Melihat detail jurnal |
| GET | /reports/daily-cutoff?report_date=YYYY-MM-DD | Admin melihat snapshot laporan otomatis pukul 17.00 WIB |
| POST | /students | Menambahkan siswa ke kelas |
| GET | /students | Melihat daftar siswa (opsional filter `?class_id=1`) |
| POST | /teachers | Membuat profil guru dari akun role teacher |
| GET | /teachers | Melihat daftar profil guru |
| POST | /classes/{class_id}/officer-periods | Menambahkan periode petugas jurnal |
| GET | /classes/{class_id}/officer-periods | Melihat riwayat petugas kelas |
| GET | /classes/{class_id}/officer-current | Melihat petugas pada tanggal tertentu (`?on_date=YYYY-MM-DD`) |
| PUT | /teachers/{teacher_id} | Mengubah NIP guru |
| DELETE | /teachers/{teacher_id} | Menonaktifkan profil guru |
| PUT | /students/{student_id} | Mengubah data atau kelas siswa |
| DELETE | /students/{student_id} | Menonaktifkan siswa tanpa menghapus data |
| PUT | /schedule-slots/{slot_id}/subject/{subject_id} | Menetapkan atau mengganti mata pelajaran |
| GET | /schedule-slots/{slot_id}/subject | Melihat mata pelajaran pada slot |
| DELETE | /schedule-slots/{slot_id}/subject | Menghapus penugasan mata pelajaran |
| GET | /notifications?user_id=1 | Melihat notifikasi milik pengguna |
| GET | /notifications?user_id=1&unread_only=true | Melihat notifikasi yang belum dibaca |
| PUT | /notifications/{notification_id}/read?user_id=1 | Menandai notifikasi sudah dibaca |

## Menjalankan tes

Regression test:

```powershell
& ".\.venv\Scripts\python.exe" -m pytest -q
```

Desktop acceptance test (backend runtime nyata, database sementara):

```powershell
& ".\.venv\Scripts\python.exe" scripts\desktop_acceptance.py
```

Acceptance test menjalankan backend dalam proses terpisah dan memakai database di folder TEMP. Skenario menguji health, setup admin pertama, login/token untuk admin, petugas kelas, dan guru; pembuatan kelas, guru, mata pelajaran, jadwal, dan penugasan piket; pembuatan jurnal dan sesi pelajaran; submit yang diblokir sebelum absensi dikonfirmasi; konfirmasi roster 40 nomor (nomor tanpa pengecualian otomatis PRESENT); penolakan pengisian absensi kedua karena JP terkunci; penolakan submit saat identitas petugas tidak cocok; penolakan review oleh guru non-piket; pembatasan akses dashboard admin berdasarkan role; pengiriman jurnal; antrean pemeriksaan; persetujuan guru piket; status akhir `APPROVED`; lalu restart backend dan verifikasi login serta data tetap tersimpan. Database uji dihapus otomatis setelah selesai. Skrip ini tidak menggunakan atau mengubah database proyek maupun `%LOCALAPPDATA%\\JejakKBM`.

## Login pertama kali

1. Siapkan database dan jalankan API.
2. Untuk pengembangan lokal, aplikasi memakai secret development bawaan. Untuk menjalankan mode production, atur environment dan secret kuat di PowerShell sebelum menjalankan API:

```powershell
$env:JEJAKKBM_ENV = "production"
$env:JEJAKKBM_SECRET_KEY = (& ".\.venv\Scripts\python.exe" -c "import secrets; print(secrets.token_urlsafe(48))")
```

Secret production wajib minimal 32 karakter. Simpan nilainya dengan aman dan gunakan secret yang sama setiap kali server dimulai ulang. Mengganti secret akan membuat token login lama tidak valid.

3. Buka `/docs`, lalu gunakan `POST /auth/bootstrap` untuk membuat admin pertama. Contoh JSON:

```json
{
  "username": "admin_sekolah",
  "full_name": "Administrator Sekolah",
  "password": "password-kuat-minimal-8"
}
```

4. Login melalui `POST /auth/login`. Gunakan access token yang diterima pada tombol **Authorize** di dokumentasi API.
5. Admin dapat membuat akun melalui `POST /users`, lalu menetapkan password melalui `PUT /users/{user_id}/password` dengan JSON `{ "password": "password-kuat" }`.
6. Akun dapat melihat identitas sendiri melalui `/auth/me`, mengganti password melalui `/auth/change-password`, dan keluar melalui `/auth/logout`.

`/auth/bootstrap`, `/auth/login`, dan `/health` tidak membutuhkan token. Endpoint lainnya memerlukan Bearer token. Operasi pengelolaan data utama dibatasi untuk admin. Tindakan yang membawa ID pelaku juga memeriksa agar ID tersebut sama dengan akun yang sedang login.

## Catatan

- Secret default di kode hanya untuk pengembangan lokal. Untuk penggunaan sekolah, selalu atur `JEJAKKBM_SECRET_KEY` sendiri dan jangan membagikannya.
- Password disimpan menggunakan PBKDF2-HMAC-SHA256. Token berlaku 8 jam; logout dan penggantian password membatalkan token lama.
- `POST /auth/bootstrap` hanya dapat berhasil sebelum admin ber-password pertama dibuat.
- Audit log mencatat pembuatan jurnal, sesi, absensi, pengiriman, review, revisi, penugasan piket. Hanya admin yang dapat membaca audit log.
- Data demo dapat dibuat dengan `& ".\.venv\Scripts\python.exe" backend/seed_demo.py`; gunakan hanya pada database latihan.
- File database lokal tidak dimasukkan ke Git.
- Jangan gunakan data pribadi siswa sungguhan untuk pengujian.
- Penugasan petugas utama belum menyediakan fitur pergantian petugas.
- Editor jadwal mingguan admin menyimpan jadwal per kelas. Setiap slot yang dapat diedit wajib memiliki nomor JP dan urutan slot yang sama dengan nomor JP.
- Waktu JP mengikuti ketentuan sekolah: JP1-JP7 berdurasi 45 menit; JP8-JP11 berdurasi 40 menit. Jam mulai dan selesai diturunkan otomatis dari nomor JP, bukan diisi manual.
- Editor mingguan hanya menerima jenis Pelajaran (LESSON) dan Kosong (FREE). Apel Senin JP1, Kokurikuler Jumat JP1-JP2, serta istirahat 10:00-10:15 dan 12:30-13:00 ditampilkan sebagai blok tetap dan tidak disimpan sebagai slot yang dapat diedit.
- Editor menyediakan impor dan ekspor template Excel (.xlsx). Impor hanya memuat draft; perubahan database baru terjadi setelah admin menekan Simpan jadwal semester.
- Penugasan guru hanya berlaku untuk slot bertipe LESSON dan akun guru aktif.
- Penugasan mata pelajaran hanya berlaku untuk slot bertipe LESSON. Satu slot memiliki maksimal satu mata pelajaran.
- Setiap siswa memiliki NIS unik dan ditempatkan pada satu kelas. Penghapusan siswa dilakukan dengan menonaktifkan data, bukan menghapus permanen.
- Profil guru terhubung ke satu akun dengan role teacher. NIP bersifat opsional dan unik jika diisi.
- Riwayat petugas jurnal disimpan per periode tanggal. Periode untuk kelas yang sama tidak boleh bertumpang tindih; `end_date` boleh kosong untuk penugasan yang masih berjalan.
- Satu kelas hanya memiliki satu jurnal per tanggal. Pembuatan jurnal memeriksa periode petugas dan aman diulang tanpa membuat jurnal duplikat. Jurnal baru berstatus `DRAFT`.
- Sesi pembelajaran hanya memakai slot `LESSON` yang berurutan pada hari jurnal, memiliki mata pelajaran yang sama, dan diajar oleh guru yang ditetapkan pada jadwal. Waktu aktual serta materi dicatat pada sesi.
- Absensi utama memakai roster anonim berdasarkan nomor absen dan dicatat per JP. Guru pengajar atau akun kelas pemilik jurnal dapat mengisi; pengisi pertama mengunci absensi JP tersebut. Status: `PRESENT`, `SICK`, `PERMITTED`, `DISPENSED`, dan `ABSENT`. Alur lama berbasis siswa bernama dipertahankan hanya untuk kompatibilitas data historis.


### Jurnal per JP dan absensi anonim

- Akun kelas dapat mengisi beberapa JP sekaligus melalui `POST /journals/{journal_id}/class-sessions/batch`. Frontend menampilkan tabel per JP; mata pelajaran dan guru diambil otomatis dari jadwal kelas. Setiap JP yang berhasil disimpan terkunci oleh pengisi pertama.
- Guru dapat membuat sesi melalui jadwal mengajar aktif. Jika akun kelas sudah mengisi JP lebih dulu, guru hanya melihat materi/waktu yang tersimpan dan dapat mengisi absensi jika belum dikonfirmasi.
- Admin dapat mengoreksi materi/waktu sesi yang terkunci selama jurnal masih berstatus `DRAFT`; koreksi dicatat di audit log.
- Absensi diisi dengan daftar pengecualian saja (Sakit, Izin, Dispensasi, Alpa). Pengisi wajib mencentang konfirmasi bahwa seluruh nomor telah diperiksa; nomor yang tidak dicantumkan otomatis disimpan sebagai `PRESENT`.
- Pengiriman absensi pertama mengunci seluruh roster aktif untuk JP tersebut. Pengiriman kedua ditolak agar data tidak ditimpa.
- `GET /journal-sessions/{session_id}/class-attendance` menampilkan semua nomor dan statusnya. `GET /journal-sessions/{session_id}/attendance/completeness` tetap menyediakan pemeriksaan kelengkapan per JP.


### Pengiriman jurnal harian

- `POST /journals/{journal_id}/submit` menerima `officer_user_id` untuk mengirim jurnal oleh petugas kelas yang ditetapkan.
- Pengiriman hanya berhasil jika jurnal masih `DRAFT`, seluruh slot jadwal bertipe `LESSON` pada hari tersebut sudah masuk ke sesi pembelajaran, dan semua siswa aktif memiliki catatan absensi pada setiap JP dalam sesi.
- Slot khusus seperti `BREAK`, `ASSEMBLY`, `COCURRICULAR`, dan `FREE` tidak memerlukan sesi pembelajaran.
- Jika pemeriksaan berhasil, status jurnal berubah menjadi `SUBMITTED`. Waktu pengiriman disimpan pada `submitted_at`; pengiriman setelah pukul 17.00 WIB atau setelah tanggal jurnal ditandai `is_late=true`. Pengiriman tetap diterima dan tidak otomatis ditolak.


### Pemeriksaan guru

- `GET /reviews/inbox` menampilkan jurnal berstatus `SUBMITTED` atau `RESUBMITTED`.
- `POST /journals/{journal_id}/review` menerima `reviewer_user_id`, `decision` (`APPROVE` atau `REQUEST_REVISION`), dan `notes`. Catatan wajib untuk revisi.
- `GET /journals/{journal_id}/reviews` menampilkan riwayat pemeriksaan.
- Guru piket dapat menyetujui atau meminta revisi. Tidak ada keputusan penolakan permanen; status berubah menjadi `APPROVED` atau `REVISION_REQUIRED`. Pemeriksa harus merupakan guru aktif yang terdaftar sebagai guru piket pada tanggal jurnal.


### Revisi dan pengiriman ulang jurnal

- `POST /journals/{journal_id}/revision/start` menerima `officer_user_id` dan mengubah jurnal `REVISION_REQUIRED` menjadi `DRAFT` agar petugas dapat memperbaiki data.
- Pengisi pertama tidak dapat mengubah materi/waktu JP setelah disimpan. Admin dapat melakukan koreksi melalui `PUT /journal-sessions/{session_id}` selama jurnal masih `DRAFT`.
- Admin dapat mengoreksi status satu nomor absensi melalui `PUT /class-attendance/{record_id}` selama jurnal masih `DRAFT`.
- Setelah diperbaiki, gunakan kembali `POST /journals/{journal_id}/submit`. Jika jurnal pernah diminta revisi, status berubah menjadi `RESUBMITTED` dan masuk kembali ke antrean pemeriksaan. Riwayat pemeriksaan sebelumnya tetap disimpan.


### Penugasan guru piket

- `POST /duty-rosters` membuat penugasan guru piket berdasarkan tanggal. Request berisi `duty_date`, `teacher_user_id`, dan `assigned_by_user_id`. Hanya admin aktif yang dapat membuat penugasan dan guru yang ditugaskan harus aktif.
- `GET /duty-rosters` menampilkan semua penugasan; gunakan `?duty_date=YYYY-MM-DD` untuk satu tanggal.
- `DELETE /duty-rosters/{roster_id}?admin_user_id=1` menghapus penugasan dengan persetujuan akun admin aktif.
- Seorang guru boleh mendapat beberapa tanggal piket, dan satu tanggal boleh memiliki beberapa guru piket. Guru yang memeriksa jurnal harus terdaftar pada tanggal jurnal tersebut.
- Request masih membawa ID pelaku untuk menghubungkan tindakan dengan data, tetapi backend memeriksa bahwa ID tersebut sama dengan identitas dari Bearer token.


### Dashboard ringkasan harian

- `GET /dashboard/daily` menampilkan ringkasan jurnal untuk tanggal hari ini.
- Background scheduler FastAPI membuat snapshot `DailyCutoffReport` setiap hari pukul 17.00 WIB selama aplikasi/server berjalan. Jika aplikasi ditutup saat cutoff, snapshot hari itu dibuat saat server berikutnya menyala.
- `GET /reports/daily-cutoff?report_date=YYYY-MM-DD` menampilkan snapshot kelas, status saat cutoff, jumlah yang sudah mengirim, dan kelas yang belum mengirim. Snapshot bersifat tetap; pengiriman setelah cutoff tetap masuk ke jurnal aktif dan ditandai terlambat.
- Gunakan `GET /dashboard/daily?report_date=YYYY-MM-DD` untuk melihat tanggal tertentu.
- Respons berisi jumlah seluruh kelas, jumlah jurnal yang dibuat, jumlah jurnal berdasarkan status (`DRAFT`, `SUBMITTED`, `RESUBMITTED`, `REVISION_REQUIRED`, `APPROVED`, `REJECTED`), serta nama kelas yang belum membuat jurnal pada tanggal tersebut.
- Dashboard menghitung berdasarkan tanggal jurnal, bukan tanggal saat data diperiksa. Kelas tanpa jadwal tetap muncul dalam daftar jika belum memiliki jurnal.


### Dashboard detail per kelas

- `GET /dashboard/classes/{class_id}` menampilkan rincian jurnal kelas untuk tanggal hari ini.
- Gunakan `?report_date=YYYY-MM-DD` untuk memilih tanggal.
- Respons berisi status jurnal (atau `MISSING` jika belum dibuat), daftar sesi, guru, mata pelajaran, JP, materi, waktu aktual, jumlah absensi per status, dan riwayat catatan pemeriksaan.
- Jika jurnal belum ada, endpoint tetap mengembalikan ringkasan kosong agar dashboard dapat menampilkan kelas yang belum mengirim jurnal.


### Notifikasi dalam aplikasi

- Saat jurnal dikirim, semua guru yang terdaftar sebagai guru piket pada tanggal jurnal menerima notifikasi.
- Saat jurnal diminta revisi, petugas kelas menerima notifikasi beserta catatan guru piket.
- Saat jurnal disetujui, petugas kelas menerima notifikasi hasil pemeriksaan.
- `GET /notifications?user_id=1` menampilkan notifikasi pengguna. Tambahkan `&unread_only=true` untuk hanya melihat yang belum dibaca.
- `PUT /notifications/{notification_id}/read?user_id=1` menandai notifikasi sebagai sudah dibaca. Hanya penerima yang boleh mengubah status baca.
- Notifikasi disimpan di database lokal. Push notification ke HP belum dibuat karena aplikasi mobile belum tersedia.
- `user_id` pada URL harus sama dengan ID dari Bearer token. Pengguna tidak dapat membaca atau mengubah notifikasi milik akun lain.


### Jadwal harian dan validasi jadwal

- `GET /classes/{class_id}/daily-schedule?on_date=YYYY-MM-DD` menampilkan slot jadwal kelas pada tanggal yang dipilih, guru terjadwal, guru yang benar-benar mengajar, dan status jurnal.
- Saat membuat atau mengubah slot, backend menolak waktu yang bertabrakan dengan slot lain pada kelas dan hari yang sama.
- Dua slot yang waktunya tepat bersebelahan tetap diperbolehkan, misalnya 08:30â€“09:15 dan 09:15â€“10:00.
- Jadwal khusus seperti Apel, Kokurikuler, Istirahat, dan kegiatan lain dimasukkan sebagai tipe slot yang sesuai. Jadwal rutin sekolah diatur melalui slot per hari.

### Laporan administrasi dan rekap KBM

- `GET /reports/class-attendance-matrix?class_id=1&start_date=YYYY-MM-DD&end_date=YYYY-MM-DD` menampilkan rekap absensi anonim berdasarkan nomor absen dan tanggal. Kode: H hadir, S sakit, I izin, D dispensasi, A alpa, dan - belum ada catatan.
- Ekspor matriks tersedia melalui `/reports/class-attendance-matrix.xlsx` dan `/reports/class-attendance-matrix.pdf` dengan filter kelas dan tanggal yang sama. PDF membagi tanggal menjadi blok maksimal 28 hari agar tabel tetap terbaca.
- `GET /reports/kbm-implementation?start_date=YYYY-MM-DD&end_date=YYYY-MM-DD` menampilkan ringkasan pelaksanaan KBM seluruh kelas. Tambahkan `&class_id=1` untuk satu kelas.
- Rekap KBM memuat JP terjadwal, JP yang tercatat dalam sesi jurnal, persentase pelaksanaan, jumlah jurnal, sesi, jurnal yang sudah disubmit, dan jurnal disetujui.
- Ekspor tersedia melalui `/reports/kbm-implementation.csv`, `/reports/kbm-implementation.xlsx`, dan `/reports/kbm-implementation.pdf` dengan parameter tanggal dan kelas yang sama.
- GUI admin menyediakan filter tanggal/kelas, tampilan tabel rekap, serta tombol ekspor CSV, Excel, dan PDF.
- GUI admin juga menyediakan tombol ekspor Excel dan PDF pada bagian rekap absensi per nomor absen.
- Semua laporan administrasi hanya dapat dibuka oleh akun admin. Rentang laporan maksimal 366 hari.
- Catatan perhitungan: JP terjadwal dihitung dari jadwal mingguan pada rentang tanggal. Hari libur dan perubahan jadwal khusus belum dikurangi, sehingga persentase adalah indikator berdasarkan jadwal rutin, bukan absensi kalender sekolah resmi.
- Endpoint `/reports/attendance` dan `/reports/attendance.csv` adalah laporan kompatibilitas untuk data absensi siswa bernama yang lama; gunakan matriks nomor absen untuk alur absensi anonim yang sekarang.


### Perlindungan riwayat jurnal

- Slot jadwal yang sudah digunakan oleh sesi jurnal tidak dapat dihapus. Backend mengembalikan HTTP 409 agar data absensi dan riwayat jurnal tetap utuh.
- Akun pengguna dapat dihapus permanen hanya jika belum dirujuk jurnal harian, sesi pembelajaran, absensi, atau pemeriksaan jurnal. Relasi operasional seperti profil guru, penugasan jadwal/piket, dan akun petugas kelas dilepas dalam transaksi yang sama; audit log dipertahankan dengan identitas pelaku dikosongkan. Akun yang sedang digunakan dan admin aktif terakhir dilindungi.
- Siswa dan profil guru tetap menggunakan penonaktifan melalui endpoint masing-masing agar catatan historis dapat ditelusuri.
- Pengisi pertama mengunci materi/waktu JP dan absensi JP. Admin dapat mengoreksi data saat jurnal masih Draft; setelah jurnal dikirim, data terkunci melalui alur biasa. Permintaan revisi mengubah status menjadi `REVISION_REQUIRED` dan petugas kelas harus memulai revisi sebelum submit ulang.
- SQLite sekarang mengaktifkan pemeriksaan foreign key pada koneksi aplikasi. Relasi yang masih dipakai tidak bisa dihapus diam-diam; data harus tetap konsisten.


## GUI Python (Flet)

GUI menggunakan Python + Flet dan kode tampilannya berada di `frontend/app.py`. Dashboard admin menampilkan tiga metrik utama; label Pantauan jurnal sekolah berada di kiri dan tanggal lengkap berwarna biru di kanan. Sidebar admin dikelompokkan menjadi UMUM, PENGGUNA, JADWAL, dan LAPORAN; Mapel berada di grup JADWAL sebelum editor jadwal dan penugasan piket. Dashboard akun kelas menampilkan tabel per JP dengan pengisian materi beberapa JP sekaligus, mapel/guru otomatis dari jadwal, absensi berbasis pengecualian, dan submit setelah kelengkapan terpenuhi. Guru melihat JP yang sudah diisi sebagai terkunci dan dapat mengisi absensi jika belum dikonfirmasi. Admin memiliki Direktori akun dengan tabel terpisah untuk akun kelas dan akun guru; kolom piket hanya ada pada tabel guru dan ringkasan hari/tanggal berada di sisi kanan bagian atas. Pengelolaan akun menyediakan ubah nama, reset password, dan penghapusan permanen yang dikonfirmasi. Admin juga memiliki panel koreksi JP Draft dan laporan cutoff harian. Pada EXE Windows, Flet berjalan sebagai aplikasi desktop native; pengguna tidak perlu membuka browser atau menjalankan server secara manual. Backend FastAPI dijalankan otomatis oleh `desktop_runtime.py` pada loopback dengan port yang dipilih otomatis. Tampilan jadwal mengajar guru diperbarui otomatis setiap 30 detik dan menyediakan tombol pembaruan manual.

## Menjalankan aplikasi

### Pengguna Windows (EXE)

Jalankan `dist/JejakKBM/JejakKBM.exe` dari folder hasil build. Distribusikan seluruh folder `dist/JejakKBM`, bukan EXE saja. Backend lokal dimulai otomatis; browser, terminal server, dan program pendamping tidak diperlukan. Data disimpan di `%LOCALAPPDATA%\\JejakKBM`.

Pada penggunaan pertama, buat akun admin melalui bagian **Setup awal administrator** di layar login. Jika database sudah memiliki admin, login menggunakan akun tersebut.

### Pengembangan dari source

Pasang dependency melalui `requirements-dev.txt`, lalu jalankan backend dan GUI secara terpisah.

Terminal pertama:

```powershell
& ".\.venv\Scripts\python.exe" -m uvicorn app.main:app --app-dir backend --reload
```

Terminal kedua:

```powershell
$env:JEJAKKBM_API_URL = "http://127.0.0.1:8000"
& ".\.venv\Scripts\python.exe" -m frontend.app
```

Dokumentasi API pengembangan tersedia di `http://127.0.0.1:8000/docs`. Langkah ini hanya untuk developer, bukan untuk menjalankan EXE.


### Backup dan restore database SQLite

Jalankan perintah dari folder utama proyek. File backup disimpan di folder `backups/` dan tidak dimasukkan ke Git.

Membuat backup:

```powershell
& ".\.venv\Scripts\python.exe" backend/manage_database.py backup
```

Melihat daftar backup:

```powershell
& ".\.venv\Scripts\python.exe" backend/manage_database.py list
```

Memulihkan backup:

1. Matikan server backend JejakKBM terlebih dahulu.
2. Lihat nama file backup dengan perintah `list`.
3. Jalankan restore menggunakan nama file yang tepat:

```powershell
& ".\.venv\Scripts\python.exe" backend/manage_database.py restore NAMA_FILE_BACKUP.db --confirm
```

Sebelum mengganti database aktif, utilitas akan membuat backup pengaman dengan label `before_restore`. File backup juga diperiksa menggunakan `PRAGMA integrity_check`. Jika pemeriksaan gagal, proses restore dibatalkan dan database aktif tidak diganti.

**Penting:** jangan hapus file backup pengaman sebelum memastikan aplikasi berjalan dan data hasil pemulihan sudah benar. Simpan salinan backup penting di media penyimpanan lain; folder backup lokal bukan pengganti backup eksternal.


## Arsitektur akses Android (persiapan, APK belum diaktifkan)

Aplikasi Windows saat ini memakai pola desktop lokal: EXE menyalakan FastAPI di `127.0.0.1`, lalu GUI mengakses API tersebut. Pola ini sengaja tetap dipertahankan untuk EXE.

APK Android harus memakai pola client-server terpisah:

- APK Flet hanya berisi antarmuka dan HTTP client.
- FastAPI berjalan pada satu komputer/server yang dapat dijangkau perangkat Android.
- SQLite berada di server yang sama dengan FastAPI; HP tidak menyimpan database sekolah masing-masing.
- Semua perangkat membaca dan menulis data melalui endpoint API yang sama.

Alamat server dapat ditentukan melalui `JEJAKKBM_API_URL` sebelum `ApiClient` dibuat, atau diberikan langsung ke `ApiClient(base_url=...)`. Alamat harus memakai HTTP atau HTTPS. Contoh alamat LAN untuk pengujian adalah `http://192.168.1.10:8000`; alamat tersebut hanya contoh, bukan alamat server yang sudah tersedia. Client juga dapat mengganti alamat dengan `set_base_url(...)` tanpa mengubah konfigurasi client lain.

**Batas keamanan deployment:** alamat HTTP LAN hanya layak untuk pengujian pada jaringan tepercaya. Untuk akses lintas jaringan/internet, backend harus ditempatkan pada server yang dikelola, diakses melalui HTTPS dengan reverse proxy, firewall yang membatasi port, secret production yang kuat, backup terjadwal, dan pemantauan. Jangan membuka port FastAPI mentah ke internet atau menyimpan secret server di APK.

**Status:** fondasi API client sudah mendukung alamat backend yang dapat dikonfigurasi. Belum ada alamat server produksi, konfigurasi server yang disimpan dari UI, backend yang dipublikasikan, atau APK yang dibangun. Build APK ditunda sampai target hosting/jaringan dan cara konfigurasi alamat server diputuskan.


## Mode server terpusat (persiapan pengujian LAN)

Mode server terpisah tersedia melalui `server_runtime.py`. Mode ini tidak mengubah EXE desktop: EXE tetap menjalankan backend lokal pada loopback dan memakai database per pengguna Windows.

Sebelum menjalankan server, tentukan file database khusus server dan secret production. Contoh PowerShell (jalankan dari folder proyek):

```powershell
$env:JEJAKKBM_DATABASE_PATH = "D:\JejakKBM-Server\jejak_kbm.db"
$env:JEJAKKBM_SECRET_KEY = (& ".\.venv\Scripts\python.exe" -c "import secrets; print(secrets.token_urlsafe(48))")
$env:JEJAKKBM_HOST = "127.0.0.1"
$env:JEJAKKBM_PORT = "8000"
& ".\.venv\Scripts\python.exe" .\server_runtime.py
```

Perintah tersebut membuat secret baru pada sesi PowerShell. Untuk pemakaian berulang, simpan secret secara aman di secret manager atau konfigurasi layanan server; jangan masukkan secret ke Git, APK, atau dokumentasi publik. Kehilangan secret akan membuat token login yang sudah diterbitkan tidak lagi valid.

Untuk uji coba LAN yang sementara pada jaringan tepercaya, ubah host menjadi `0.0.0.0` dan tambahkan opt-in eksplisit:

```powershell
$env:JEJAKKBM_HOST = "0.0.0.0"
$env:JEJAKKBM_ALLOW_LAN = "1"
& ".\.venv\Scripts\python.exe" .\server_runtime.py
```

Akses dari HP menggunakan alamat IPv4 komputer server, misalnya `http://192.168.1.10:8000` (alamat contoh, bukan alamat aktual). Firewall hanya boleh mengizinkan port server pada profil jaringan privat yang sesuai. Jangan gunakan HTTP LAN untuk data sekolah sungguhan atau jaringan yang tidak tepercaya: HTTP tidak mengenkripsi token Bearer. Untuk pemakaian nyata, pasang HTTPS melalui reverse proxy, batasi akses jaringan, dan siapkan backup serta pemantauan. Jangan meneruskan port FastAPI mentah ke internet.

Server menolak konfigurasi tanpa path database absolut dan secret minimal 32 karakter. Bind non-loopback juga ditolak kecuali `JEJAKKBM_ALLOW_LAN=1` diberikan. File database server harus terpisah dari database EXE dan database development. Backup sebelum migrasi atau memindahkan data.

**Status:** entry point dan validasi konfigurasi server sudah tersedia; belum ada server yang dijalankan pada jaringan, belum ada firewall atau HTTPS yang dikonfigurasi, dan APK belum dibangun.


## Catatan rilis desktop dan waktu sekolah

- Folder distribusi Windows tunggal adalah dist/JejakKBM/. Jangan memakai atau membuat folder distribusi kedua untuk pengujian frontend.
- Build script menghapus dan membangun ulang hanya dist/JejakKBM/; pastikan aplikasi dari folder tersebut sudah ditutup sebelum build.
- JejakKBM memakai WIB tetap (UTC+7) karena operasional sekolah berada di Jawa Timur. Backend tidak lagi memakai database zona waktu IANA; build EXE mengecualikan paket data tzdata karena waktu sekolah cukup WIB tetap. Paket tzdata masih dapat terpasang sebagai dependency transitif tooling/library lain di virtualenv, tetapi tidak masuk ke distribusi EXE.
- Editor jadwal semester mengikat draft pada kelas yang dipilih. Jika kelas diganti saat draft belum disimpan, pilihan kelas ditahan dan tombol Buang draft & muat ulang akan membuang draft serta membuka kelas tujuan yang dipilih. Menyimpan draft tetap menyimpan ke ID kelas aktif.
- Label login: Username / Kode Guru. Label laporan: Rekap Absensi dan Rekap KBM.


### Editor jadwal per kelas

- Pemilihan kelas langsung menampilkan jadwal kelas tersebut tanpa tombol muat ulang.
- Draft yang belum disimpan disimpan terpisah per kelas di memori. Berpindah kelas tidak membuang draft kelas sebelumnya; kembali ke kelas itu memulihkan draft-nya.
- Tombol Muat ulang jadwal hanya menyegarkan kelas aktif dari database dan ditolak jika kelas tersebut masih memiliki draft belum disimpan.
- Simpan jadwal semester selalu mengirim data ke endpoint ID kelas yang sedang dipilih.
- Form login memakai satu kolom Username / Kode Guru: nama kelas untuk akun kelas, kode guru untuk guru, username untuk admin.
