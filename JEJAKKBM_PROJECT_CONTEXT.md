# JejakKBM --- Project Context & Development Blueprint

**Dokumen handoff untuk AI coding assistant**\
Versi: 1.0 \| Status: Pra-implementasi\
Nama: **JejakKBM --- Sistem Jurnal Kegiatan Belajar Mengajar Digital**

------------------------------------------------------------------------

## 0. Instruksi untuk AI Pengembang

Baca dokumen ini sebelum mengubah atau membuat kode. Dokumen ini adalah
sumber konteks utama proyek.

Aturan kerja: 1. Jangan mengubah tujuan atau aturan bisnis tanpa
persetujuan pengguna. 2. Jangan mengarang jawaban untuk keputusan yang
belum ditetapkan. Tandai sebagai **OPEN DECISION** dan tanyakan jika
memengaruhi implementasi. 3. Kerjakan satu fitur sampai implementasi dan
pengujiannya selesai sebelum berpindah fitur. 4. Sebelum mengubah kode,
jelaskan tujuan, file yang akan diubah, alur logika, dampak
database/API/UI, dan rencana pengujian. 5. Setelah perubahan, laporkan
file yang berubah, implementasi, hasil tes, langkah uji manual, dan
pekerjaan tersisa. 6. Jangan melakukan git commit/push; pengguna
mengerjakannya sendiri. 7. Jangan menghapus database atau data pengguna
saat migrasi. 8. Jangan menambah dependency tanpa alasan yang jelas. 9.
Backend adalah sumber kebenaran untuk authentication, authorization,
validasi, waktu, dan status jurnal. 10. Jangan menyatakan fitur selesai
hanya karena UI dibuat. Acceptance criteria harus terpenuhi. 11. Jangan
melakukan perubahan besar lintas modul tanpa membagi pekerjaan dan
meminta persetujuan. 12. Jika implementasi yang ada berbeda dari
dokumen, periksa kondisi aktual dan jelaskan konflik sebelum
mengubahnya.

------------------------------------------------------------------------

# 1. Ringkasan Proyek

## 1.1 Latar belakang

Di sekolah terdapat administrasi **jurnal kelas**, yaitu buku fisik
untuk merekam keberlangsungan Kegiatan Belajar Mengajar (KBM). Isinya
mencakup kehadiran guru, kehadiran siswa, materi pembelajaran, dan
pelaksanaan berdasarkan jam pelajaran. **1 JP = 45 menit.**

Masalah proses fisik: - Siswa harus mengambil jurnal sebelum JP 1; kelas
yang jauh membutuhkan waktu dan tenaga. - Siswa harus mengembalikan
jurnal setelah KBM dan mencari tanda tangan guru. - Guru mungkin sudah
tidak berada di sekolah ketika siswa selesai, sehingga proses
pengembalian tertunda. - Guru harus mencatat waktu aktual berakhirnya
pelajaran secara manual. - Tumpukan jurnal menyulitkan pencarian dan
pengambilan untuk hari berikutnya. - Pencatatan fisik menimbulkan
redundansi, pencarian lambat, dan rekapitulasi sulit.

## 1.2 Solusi

JejakKBM adalah sistem digital untuk mencatat, mengelola, mengirim,
memverifikasi, dan mengarsipkan jurnal KBM berdasarkan kelas, tanggal,
jadwal, dan JP.

Guru mengisi materi, kehadiran siswa, dan waktu aktual pembelajaran.
Petugas kelas melaporkan kondisi yang menjadi kewenangannya, memeriksa
kelengkapan, lalu mengirim jurnal harian. Guru piket memverifikasi
melalui antrean digital.

**Jurnal yang sudah dikirim dianggap sudah dikumpulkan walaupun belum
diverifikasi. Siswa tidak perlu menunggu persetujuan guru piket untuk
pulang.**

## 1.3 Tujuan

-   Menghilangkan kebutuhan mengambil dan mengembalikan buku fisik.
-   Mengurangi ketergantungan pada tanda tangan langsung.
-   Mencatat KBM secara terstruktur.
-   Memperjelas tanggung jawab guru, petugas kelas, dan guru piket.
-   Memudahkan verifikasi, pencarian, rekapitulasi, dan audit.

## 1.4 Bukan tujuan MVP

JejakKBM bukan LMS penuh. MVP tidak mencakup pengelolaan tugas akademik,
materi belajar lengkap, chat internal, pengganti seluruh sistem
akademik, analitik AI, atau integrasi WhatsApp otomatis.

------------------------------------------------------------------------

# 2. Platform dan Arsitektur

## 2.1 Target

-   Utama: Android / mobile-first.
-   Tambahan: dashboard web untuk administrator (cakupan MVP masih perlu
    dikonfirmasi).
-   Backend: Python.
-   API: REST melalui HTTPS.
-   Database: PostgreSQL.

## 2.2 Rekomendasi teknologi

  -----------------------------------------------------------------------
  Lapisan                             Rekomendasi
  ----------------------------------- -----------------------------------
  Backend                             Python + FastAPI

  Validasi                            Pydantic

  ORM                                 SQLAlchemy

  Migrasi database                    Alembic

  Database                            PostgreSQL

  Auth                                JWT dengan strategi refresh yang
                                      aman

  Password hashing                    Argon2id atau bcrypt

  Android                             Flutter (rekomendasi)

  Alternatif Android                  Kivy, jika Python pada client
                                      menjadi persyaratan kuat

  Admin web                           Frontend web terpisah; framework
                                      diputuskan kemudian

  Push notification                   Firebase Cloud Messaging, tahap
                                      lanjutan

  Testing                             pytest + HTTPX/TestClient

  Development environment             Docker Compose opsional
  -----------------------------------------------------------------------

**Belum final:** framework Android dan apakah dashboard web masuk MVP.
Rekomendasi awal Flutter untuk client, FastAPI untuk backend. Jangan
membuat dua frontend sebelum kontrak API dan alur inti stabil.

## 2.3 Prinsip arsitektur

1.  Backend menjadi sumber kebenaran.
2.  Semua permission diperiksa di backend, bukan hanya menyembunyikan
    tombol UI.
3.  Gunakan Role-Based Access Control (RBAC).
4.  Pisahkan master data, jadwal, jurnal, sesi, kehadiran, review, dan
    audit.
5.  Simpan timestamp secara konsisten dan tampilkan dalam zona waktu
    sekolah.
6.  Simpan snapshot jadwal pada jurnal agar perubahan jadwal baru tidak
    mengubah rekam historis.
7.  Gunakan database migration.
8.  Audit semua tindakan penting.
9.  Tangani request gagal dan koneksi tidak stabil.
10. Jangan mengimplementasikan offline sync penuh sebelum aturan konflik
    data dirancang.

------------------------------------------------------------------------

# 3. Role dan Hak Akses

Gunakan satu sistem login. Role menentukan izin dan menu. Satu akun
dapat memiliki lebih dari satu role, misalnya guru yang juga bertugas
sebagai guru piket.

## 3.1 Administrator

-   Mengelola akun, siswa, guru, kelas, dan mata pelajaran.
-   Mengelola anggota kelas.
-   Menetapkan satu petugas jurnal utama per kelas.
-   Mengelola jadwal mingguan, slot JP, dan perubahan jadwal per
    tanggal.
-   Menetapkan jadwal guru piket.
-   Melihat laporan sesuai kewenangan.

## 3.2 Petugas kelas (siswa yang ditunjuk)

-   Melihat jadwal dan jurnal kelas hari ini.
-   Melengkapi bagian jurnal yang menjadi tanggung jawabnya.
-   Memeriksa kelengkapan dan mengirim jurnal harian.
-   Menerima notifikasi revisi dan mengajukan perbaikan.

**Batasan:** petugas kelas tidak boleh mengisi atau mengubah kehadiran
siswa atas nama guru. Setiap kelas memiliki satu petugas utama aktif
pada satu periode. Penunjukan pengganti sementara bila petugas utama
absen masih perlu disahkan.

## 3.3 Guru pengajar

-   Melihat jadwal mengajar.
-   Mengisi materi pembelajaran.
-   Mengisi kehadiran siswa.
-   Mencatat waktu aktual mulai dan selesai KBM.
-   Mengonfirmasi pertanggungjawaban atas data.

**Aturan:** hanya guru pengajar yang berwenang mengisi kehadiran siswa.
Guru hanya dapat mengubah sesi yang menjadi kewenangannya, kecuali ada
penugasan resmi.

## 3.4 Guru piket

Guru piket adalah guru yang ditugaskan pada tanggal tertentu, bukan
harus akun permanen terpisah. 1. Guru login dengan akun biasa. 2.
Backend memeriksa penugasan piket pada tanggal itu. 3. Jika ditugaskan,
menu/izin verifikasi aktif. 4. Guru piket melihat antrean, memeriksa
jurnal, lalu menyetujui, meminta revisi, atau menolak dengan alasan.

Jangan meminta login kedua. Identitas akun dan penugasan piket dari
database menjadi dasar izin.

------------------------------------------------------------------------

# 4. Aturan Bisnis yang Sudah Diputuskan

  -----------------------------------------------------------------------
  ID                                  Aturan
  ----------------------------------- -----------------------------------
  BR-001                              Satu JP berdurasi 45 menit.

  BR-002                              Kehadiran siswa per JP/sesi hanya
                                      diisi oleh guru pengajar.

  BR-003                              Beberapa JP berurutan boleh
                                      digabung jika pembelajaran
                                      berkelanjutan.

  BR-004                              Jurnal yang sudah dikirim tetap
                                      dianggap sudah dikirim walaupun
                                      belum diverifikasi.

  BR-005                              Siswa tidak harus menunggu
                                      verifikasi untuk pulang.

  BR-006                              Setiap kelas memiliki satu petugas
                                      jurnal utama.

  BR-007                              Petugas kelas memeriksa kelengkapan
                                      dan mengirim jurnal harian.

  BR-008                              Guru piket dapat menyetujui,
                                      meminta revisi, atau menolak dengan
                                      alasan.

  BR-009                              Jam kosong yang memang dijadwalkan
                                      tidak perlu memiliki catatan sesi
                                      KBM.

  BR-010                              Sistem membedakan waktu jadwal dan
                                      waktu aktual KBM.

  BR-011                              Riwayat perubahan dan verifikasi
                                      harus dapat ditelusuri.

  BR-012                              Petugas kelas tidak boleh mengisi
                                      kehadiran siswa.
  -----------------------------------------------------------------------

Jangan menyamakan status: - belum dikirim; - sudah dikirim; - sedang
diperiksa; - diminta revisi; - dikirim ulang; - disetujui.

`SUBMITTED` atau `UNDER_REVIEW` bukan "belum mengumpulkan".

------------------------------------------------------------------------

# 5. Aturan Jadwal Sekolah

## 5.1 Ketentuan yang sudah diberikan

  -----------------------------------------------------------------------
  Kondisi                             Ketentuan
  ----------------------------------- -----------------------------------
  Durasi JP                           45 menit

  Senin JP 1                          07.00--07.45 adalah apel; tidak
                                      perlu jurnal KBM, tampilkan sebagai
                                      Apel

  Istirahat 1                         10.00--10.15

  Istirahat 2                         12.00--12.30

  Jumat                               Dua JP pertama adalah kokurikuler

  Jam kosong                          Tidak perlu dipertanggungjawabkan
                                      sebagai sesi KBM

  Jadwal                              Dikelola administrator per kelas
  -----------------------------------------------------------------------

Istirahat disebut sebagai aturan harian dalam rancangan awal; penerapan
pada Jumat dan hari khusus perlu dikonfirmasi.

## 5.2 Tipe slot

-   `LESSON`: pelajaran reguler.
-   `ASSEMBLY`: apel.
-   `COCURRICULAR`: kokurikuler.
-   `BREAK`: istirahat.
-   `FREE`: jam kosong.
-   `SPECIAL_EVENT`: kegiatan khusus.

Slot non-KBM tidak boleh memaksa guru mengisi jurnal pelajaran.

## 5.3 Jadwal tetap dan pengecualian

Sistem harus mendukung: - jadwal mingguan berdasarkan kelas dan hari; -
slot JP, waktu, guru, dan mata pelajaran; - perubahan jadwal untuk
tanggal tertentu; - perubahan guru/kegiatan sementara; - penugasan guru
piket per tanggal.

Perubahan tanggal tertentu tidak boleh menimpa jadwal permanen. Jurnal
historis harus mempertahankan snapshot jadwal saat jurnal dibuat.

------------------------------------------------------------------------

# 6. Alur Operasional

## 6.1 Persiapan hari sekolah

1.  Sistem menentukan tanggal/hari sekolah.
2.  Mengambil jadwal kelas yang berlaku.
3.  Menerapkan pengecualian tanggal tertentu.
4.  Menyediakan jurnal harian untuk kelas.
5.  Petugas kelas dan guru melihat informasi sesuai role.

Pembuatan jurnal harus idempotent: proses berulang tidak menghasilkan
jurnal ganda untuk kelas dan tanggal yang sama.

## 6.2 Pengisian guru

1.  Guru login dan melihat jadwal.
2.  Membuka sesi/slot yang menjadi tanggung jawabnya.
3.  Mengisi materi.
4.  Mengisi kehadiran siswa.
5.  Mencatat waktu aktual mulai dan selesai.
6.  Menyatakan data benar/bertanggung jawab.
7.  Backend menyimpan aktor dan timestamp.

Waktu aktual idealnya berasal dari server ketika guru menekan tombol
mulai/selesai. Sediakan koreksi manual dengan alasan jika terjadi
kesalahan teknis/lupa menekan tombol. Koreksi harus diaudit.

## 6.3 Penggabungan JP

Satu sesi dapat mencakup satu atau beberapa JP berurutan jika
pembelajaran berkelanjutan.

Validasi: - JP berurutan; - kelas dan tanggal sama; - tidak melewati
istirahat atau kegiatan khusus; - tidak bertabrakan dengan sesi lain; -
guru yang ditetapkan pada jadwal; - sesi menyimpan daftar JP
yang dicakup.

Contoh: JP 2 dan JP 3 dapat menjadi satu sesi. JP 4 yang berbeda mata
pelajaran menjadi sesi lain.

## 6.4 Ketidakhadiran guru

Aplikasi tidak menyediakan fitur pelaporan ketidakhadiran atau pengelolaan guru pengganti. Sesi pembelajaran hanya dicatat oleh guru yang ditetapkan pada jadwal. Petugas kelas tidak mengisi materi atau absensi atas nama guru.

## 6.5 Jam kosong

Slot bertipe `FREE` tidak memerlukan sesi. Aplikasi tidak menyediakan pencatatan khusus untuk ketidakhadiran guru.

## 6.6 Pengiriman jurnal

1.  Petugas memeriksa kelengkapan.
2.  Backend memeriksa seluruh slot yang wajib memiliki catatan.
3.  Slot non-KBM dan jam kosong terjadwal dikecualikan.
4.  Data belum terkonfirmasi ditampilkan dengan jelas.
5.  Jika syarat terpenuhi, petugas menekan Kirim Jurnal.
6.  Backend mengunci versi kiriman dan mencatat waktu.
7.  Jurnal masuk antrean guru piket.
8.  Petugas boleh pulang tanpa menunggu verifikasi.

## 6.7 Verifikasi guru piket

Guru piket melihat kelas/tanggal, petugas, sesi/JP, guru, materi,
kehadiran, waktu aktual, data belum
terkonfirmasi, dan riwayat revisi.

Tindakan: - `APPROVE`: menyetujui. - `REQUEST_REVISION`: meminta
perbaikan dengan catatan. - `REJECT`: menolak dengan alasan wajib.

------------------------------------------------------------------------

# 7. State Machine Jurnal

Status: 1. `DRAFT`: jurnal tersedia dan masih dilengkapi. 2.
`READY_TO_SUBMIT`: semua bagian wajib lengkap. 3. `SUBMITTED`: petugas
mengirim jurnal. 4. `UNDER_REVIEW`: guru piket sedang memeriksa. 5.
`REVISION_REQUIRED`: perbaikan diminta. 6. `RESUBMITTED`: jurnal
perbaikan dikirim ulang. 7. `APPROVED`: jurnal disetujui.

Alur:

``` text
DRAFT
  |
  v
READY_TO_SUBMIT
  |
  v
SUBMITTED
  |
  v
UNDER_REVIEW
  |             \
  v              v
APPROVED     REVISION_REQUIRED
                    |
                    v
                RESUBMITTED
                    |
                    v
                UNDER_REVIEW
```

Aturan: - `SUBMITTED` berarti kewajiban pengiriman telah dilakukan. -
`UNDER_REVIEW` tidak berarti siswa harus menunggu. - Setelah dikirim,
jurnal tidak boleh diedit langsung. - Revisi membuat versi/riwayat
baru. - `APPROVED` tidak boleh diedit langsung; koreksi setelah
disetujui harus melalui prosedur khusus dan audit. - Setiap transisi
menyimpan aktor, waktu, dan catatan. - Status kesiapan boleh dihitung
atau disimpan, tetapi backend harus menjadi pemeriksa.

------------------------------------------------------------------------

# 8. Waktu Aktual KBM

Sistem membedakan waktu jadwal, aktual mulai, dan aktual selesai.

Contoh: - Jadwal: 07.45--09.15. - Aktual: 07.51--09.22. - Selisih mulai:
+6 menit. - Selisih selesai: +7 menit.

Rumus: `selisih = waktu_aktual - waktu_jadwal`.

Positif berarti lebih lambat; negatif berarti lebih awal.

Catatan: - Waktu sesi bukan otomatis waktu kepulangan siswa. - Definisi
waktu aktual harus disepakati sekolah. - Gunakan waktu server. - Koreksi
manual harus menyimpan nilai awal, nilai koreksi, alasan, pelaku, dan
waktu. - Jangan menyimpulkan keterlambatan hanya dari waktu aplikasi
dibuka.

------------------------------------------------------------------------

# 9. Rancangan Database Konseptual

Ini daftar entitas awal, bukan skema SQL final. Buat ERD, constraint,
index, dan migration sebelum implementasi final.

  Tabel                       Fungsi
  --------------------------- -----------------------------------------------
  `users`                     Akun dan password hash
  `roles`                     Daftar role
  `user_roles`                Relasi akun-role
  `students`                  Profil siswa
  `teachers`                  Profil guru
  `classes`                   Data kelas
  `class_members`             Anggota kelas
  `class_officers`            Penugasan petugas utama per periode
  `subjects`                  Mata pelajaran
  `schedules`                 Jadwal mingguan
  `schedule_slots`            JP, waktu, jenis kegiatan, guru, mapel
  `schedule_exceptions`       Perubahan jadwal tanggal tertentu
  `duty_assignments`          Penugasan guru piket
  `daily_journals`            Jurnal harian kelas
  `learning_sessions`         Sesi pembelajaran, dapat mencakup beberapa JP
  `session_periods`           JP yang dicakup sesi
  `attendance_records`        Kehadiran siswa per sesi
  `journal_reviews`           Pemeriksaan guru piket
  `journal_revisions`         Riwayat revisi
  `notifications`             Notifikasi
  `audit_logs`                Riwayat tindakan penting

Constraint penting: - satu jurnal per kelas per tanggal; - satu petugas
utama aktif per kelas dalam rentang tanggal sama; - JP tidak boleh
dipakai dua sesi yang bertabrakan; - sesi hanya mencakup JP valid dan
berurutan; - kehadiran harus memiliki guru pengisi berwenang; - review
menyimpan guru piket, keputusan, waktu, catatan; - perubahan status
memiliki aktor dan timestamp; - jadwal historis tetap konsisten ketika
master jadwal berubah.

------------------------------------------------------------------------

# 10. Struktur Folder Rekomendasi

``` text
JejakKBM/
├── README.md
├── JEJAKKBM_PROJECT_CONTEXT.md
├── .gitignore
├── .env.example
├── docker-compose.yml
│
├── docs/
│   ├── requirements/
│   │   ├── SRS.md
│   │   ├── BUSINESS_RULES.md
│   │   └── USER_STORIES.md
│   ├── architecture/
│   │   ├── SYSTEM_ARCHITECTURE.md
│   │   ├── ERD.md
│   │   ├── API_CONTRACT.md
│   │   └── JOURNAL_STATE_MACHINE.md
│   ├── operations/
│   │   ├── SCHOOL_SCHEDULE_RULES.md
│   │   └── DEPLOYMENT.md
│   └── decisions/
│       └── ADR-0001-initial-architecture.md
│
├── backend/
│   ├── pyproject.toml
│   ├── alembic.ini
│   ├── alembic/
│   │   ├── env.py
│   │   └── versions/
│   ├── app/
│   │   ├── main.py
│   │   ├── core/
│   │   │   ├── config.py
│   │   │   ├── security.py
│   │   │   ├── permissions.py
│   │   │   ├── exceptions.py
│   │   │   └── logging.py
│   │   ├── db/
│   │   │   ├── base.py
│   │   │   ├── session.py
│   │   │   └── seed.py
│   │   ├── models/
│   │   │   ├── user.py
│   │   │   ├── role.py
│   │   │   ├── student.py
│   │   │   ├── teacher.py
│   │   │   ├── classroom.py
│   │   │   ├── subject.py
│   │   │   ├── schedule.py
│   │   │   ├── journal.py
│   │   │   ├── learning_session.py
│   │   │   ├── attendance.py
│   │   │   ├── review.py
│   │   │   ├── notification.py
│   │   │   └── audit_log.py
│   │   ├── schemas/
│   │   │   ├── auth.py
│   │   │   ├── user.py
│   │   │   ├── schedule.py
│   │   │   ├── journal.py
│   │   │   ├── learning_session.py
│   │   │   ├── attendance.py
│   │   │   └── review.py
│   │   ├── api/
│   │   │   ├── deps.py
│   │   │   └── v1/
│   │   │       ├── router.py
│   │   │       └── endpoints/
│   │   │           ├── auth.py
│   │   │           ├── users.py
│   │   │           ├── classes.py
│   │   │           ├── teachers.py
│   │   │           ├── schedules.py
│   │   │           ├── journals.py
│   │   │           ├── sessions.py
│   │   │           ├── attendance.py
│   │   │           ├── reviews.py
│   │   │           ├── notifications.py
│   │   │           └── reports.py
│   │   ├── services/
│   │   │   ├── auth_service.py
│   │   │   ├── schedule_service.py
│   │   │   ├── journal_service.py
│   │   │   ├── session_service.py
│   │   │   ├── attendance_service.py
│   │   │   ├── submission_service.py
│   │   │   ├── review_service.py
│   │   │   ├── notification_service.py
│   │   │   └── audit_service.py
│   │   └── utils/
│   │       ├── datetime.py
│   │       └── pagination.py
│   └── tests/
│       ├── conftest.py
│       ├── unit/
│       ├── integration/
│       └── api/
│
├── mobile/
│   └── README.md
│   # Project Flutter/Kivy dibuat setelah framework diputuskan.
├── admin_web/
│   └── README.md
│   # Dashboard dibuat setelah cakupan dan framework diputuskan.
├── scripts/
│   ├── seed_demo_data.*
│   └── backup_db.*
└── deployment/
    ├── Dockerfile.backend
    └── README.md
```

Tanggung jawab folder: - `models/`: tabel dan relasi ORM. - `schemas/`:
validasi dan bentuk request/response. - `api/`: endpoint HTTP; hindari
business logic kompleks di endpoint. - `services/`: aturan bisnis. -
`core/`: konfigurasi, keamanan, permission, logging, exception. -
`tests/`: unit, integration, API tests. - `docs/`: kontrak
implementasi. - `mobile/` dan `admin_web/`: frontend terpisah dari
backend.

Struktur boleh disesuaikan dengan alasan teknis, tetapi pemisahan
tanggung jawab harus dijaga.

------------------------------------------------------------------------

# 11. Rancangan API Awal

Endpoint berikut konseptual; kontrak final dibuat di
`docs/architecture/API_CONTRACT.md`.

**Auth** - `POST /api/v1/auth/login` - `POST /api/v1/auth/refresh` -
`POST /api/v1/auth/logout` - `GET /api/v1/auth/me`

**Master data** - `GET/POST /api/v1/classes` -
`GET/POST /api/v1/students` - `GET/POST /api/v1/teachers` -
`GET/POST /api/v1/subjects` - `GET/POST /api/v1/users` -
`GET/POST /api/v1/class-officers`

**Schedule** - `GET /api/v1/classes/{class_id}/schedule` -
`POST /api/v1/schedules` - `PATCH /api/v1/schedules/{schedule_id}` -
`POST /api/v1/schedule-exceptions` -
`GET /api/v1/duty-assignments/today`

**Journal/session** - `GET /api/v1/journals/today` -
`GET /api/v1/journals/{journal_id}` - `GET /api/v1/journals/history` -
`POST /api/v1/journals/{journal_id}/submit` -
`POST /api/v1/journals/{journal_id}/sessions` -
`PATCH /api/v1/sessions/{session_id}` -
`POST /api/v1/sessions/{session_id}/start` -
`POST /api/v1/sessions/{session_id}/finish` -
`POST /api/v1/sessions/{session_id}/confirm`

**Attendance** - `GET /api/v1/sessions/{session_id}/attendance` -
`PUT /api/v1/sessions/{session_id}/attendance`

Backend wajib memverifikasi guru pengisi sebagai guru pengajar yang
berwenang.

**Review** - `GET /api/v1/reviews/inbox` -
`POST /api/v1/journals/{journal_id}/review` -
`POST /api/v1/journals/{journal_id}/revisions` -
`POST /api/v1/journals/{journal_id}/resubmit`

**Reports** - `GET /api/v1/reports/journals` -
`GET /api/v1/reports/attendance` - `GET /api/v1/reports/teaching-time`

------------------------------------------------------------------------

# 12. Non-Functional Requirements

## Security

-   Password disimpan sebagai hash kuat, bukan plaintext.
-   Permission dan ownership diperiksa backend.
-   Endpoint sensitif membutuhkan autentikasi.
-   Batasi akses data siswa berdasarkan kewenangan.
-   Jangan mengekspos data pribadi dalam log.
-   Gunakan HTTPS pada deployment.
-   Pertimbangkan rate limiting untuk autentikasi.

## Data integrity

-   Gunakan foreign key dan constraint.
-   Gunakan transaksi untuk submit/review.
-   Cegah jurnal ganda dan JP bertabrakan.
-   Gunakan audit log.
-   Migrasi tidak boleh menghapus data.

## Reliability

-   Tangani koneksi gagal dan request berulang.
-   Draft tidak boleh hilang karena request gagal.
-   Operasi penting harus aman terhadap retry.
-   Sediakan backup dan prosedur restore.
-   Catat error yang dapat ditelusuri.

## Usability

-   Mobile-first.
-   Form sesuai role dan sesingkat mungkin.
-   Status jurnal mudah dibedakan.
-   Bahasa UI Indonesia yang jelas.
-   Konfirmasi sebelum tindakan final.
-   Error menjelaskan cara memperbaiki.

## Auditability

Minimal simpan aktor, jenis tindakan, entitas, waktu, nilai
sebelum/sesudah untuk perubahan penting, dan alasan koreksi/revisi.

------------------------------------------------------------------------

# 13. Task List / Development Objectives

Semua task dimulai dengan status `TODO`. Jangan tandai selesai sebelum
acceptance criteria terpenuhi.

## Phase 0 --- Product Definition & Decisions

-   [ ] P0-01 Konfirmasi nama dan deskripsi final.
-   [ ] P0-02 Putuskan framework Android (Flutter/Kivy).
-   [ ] P0-03 Putuskan apakah admin web masuk MVP.
-   [ ] P0-04 Konfirmasi aturan istirahat pada Jumat/hari khusus.
-   [ ] P0-05 Putuskan prosedur pengganti petugas kelas utama.
-   [ ] P0-06 Tetapkan kode kehadiran resmi (H/I/S/D) dan definisinya.
-   [ ] P0-07 Tetapkan siapa yang boleh mengoreksi kehadiran.
-   [ ] P0-08 Tetapkan batas waktu submit/verifikasi jika ada.
    menghalangi submit.
-   [ ] P0-10 Definisikan waktu aktual secara resmi.
-   [ ] P0-11 Finalisasi SRS dan business rules.

**Acceptance:** keputusan yang memengaruhi skema, permission, dan
workflow terdokumentasi; tidak ada asumsi kritis.

## Phase 1 --- Repository & Backend Foundation

-   [ ] P1-01 Buat struktur repository.
-   [ ] P1-02 Buat Python environment dan dependency management.
-   [ ] P1-03 Konfigurasi FastAPI.
-   [ ] P1-04 Buat `.env.example` dan konfigurasi aplikasi.
-   [ ] P1-05 Siapkan PostgreSQL development.
-   [ ] P1-06 Integrasikan SQLAlchemy.
-   [ ] P1-07 Integrasikan Alembic.
-   [ ] P1-08 Buat health-check endpoint.
-   [ ] P1-09 Tambahkan logging dan exception handling.
-   [ ] P1-10 Siapkan pytest dan smoke tests.

**Acceptance:** backend berjalan sesuai README, koneksi DB berhasil,
migration awal berjalan, tes dasar lulus.

## Phase 2 --- Authentication & Authorization

-   [ ] P2-01 Model user.
-   [ ] P2-02 Model role dan user-role.
-   [ ] P2-03 Password hashing.
-   [ ] P2-04 Login.
-   [ ] P2-05 Refresh/logout sesuai strategi.
-   [ ] P2-06 Endpoint current user.
-   [ ] P2-07 Permission dependencies.
-   [ ] P2-08 Test akses berdasarkan role.
-   [ ] P2-09 Test akses lintas kelas/ownership.

**Acceptance:** password tidak plaintext; user tanpa izin mendapat 403;
user tidak dapat membaca/mengubah data kelas lain dengan mengganti ID.

## Phase 3 --- Master Data

-   [ ] P3-01 Model/migration kelas.
-   [ ] P3-02 Model/migration siswa.
-   [ ] P3-03 Model/migration guru.
-   [ ] P3-04 Model/migration mata pelajaran.
-   [ ] P3-05 Relasi siswa-kelas.
-   [ ] P3-06 Penugasan satu petugas utama per kelas/periode.
-   [ ] P3-07 CRUD master data administrator.
-   [ ] P3-08 Validasi data unik dan relasi.
-   [ ] P3-09 Seed data demo.

**Acceptance:** admin mengelola data; relasi akun benar; tidak ada dua
petugas utama aktif bersamaan untuk kelas/periode yang sama.

## Phase 4 --- Schedule Engine

-   [ ] P4-01 Model jadwal mingguan.
-   [ ] P4-02 Model slot JP dan tipe kegiatan.
-   [ ] P4-03 Durasi JP 45 menit.
-   [ ] P4-04 Aturan apel Senin JP 1.
-   [ ] P4-05 Kokurikuler Jumat dua JP pertama.
-   [ ] P4-06 Slot istirahat.
-   [ ] P4-07 Slot jam kosong.
-   [ ] P4-08 Pengecualian jadwal per tanggal.
-   [ ] P4-09 Penugasan guru piket.
-   [ ] P4-10 Generator jadwal harian.
-   [ ] P4-11 Snapshot jadwal pada jurnal.
-   [ ] P4-12 Test konflik dan perubahan jadwal.

**Acceptance:** jadwal sesuai aturan yang dikonfirmasi; slot non-KBM
benar; perubahan tanggal tidak mengubah jadwal permanen atau jurnal
historis.

## Phase 5 --- Daily Journal & Learning Sessions

-   [ ] P5-01 Model jurnal harian.
-   [ ] P5-02 Satu jurnal per kelas/tanggal.
-   [ ] P5-03 Pembuatan jurnal idempotent.
-   [ ] P5-04 Model sesi pembelajaran.
-   [ ] P5-05 Relasi sesi ke satu/beberapa JP.
-   [ ] P5-06 Validasi JP berurutan dan tidak overlap.
-   [ ] P5-07 Validasi guru sesuai jadwal/penugasan.
-   [ ] P5-08 Endpoint jurnal hari ini.
-   [ ] P5-09 Endpoint draft sesi.
-   [ ] P5-10 Pengisian materi.
-   [ ] P5-11 Konfirmasi tanggung jawab guru.
-   [ ] P5-12 Test sesi tunggal, gabungan, dan slot non-KBM.

**Acceptance:** jurnal muncul tepat; sesi gabungan valid; JP tidak
dipakai dua kali; sesi tidak melewati istirahat/kegiatan khusus;
snapshot historis tetap.

## Phase 6 --- Attendance

-   [ ] P6-01 Model kehadiran.
-   [ ] P6-02 Definisikan kode kehadiran setelah konfirmasi.
-   [ ] P6-03 Endpoint daftar siswa per sesi.
-   [ ] P6-04 Endpoint isi/perbarui kehadiran.
-   [ ] P6-05 Hanya guru pengajar berwenang dapat mengisi.
-   [ ] P6-06 Simpan aktor dan timestamp.
-   [ ] P6-07 Koreksi dengan audit log.
-   [ ] P6-08 Test akses petugas kelas/guru piket terhadap endpoint.

**Acceptance:** petugas kelas tidak dapat mengubah kehadiran melalui
API; setiap catatan punya pengisi; koreksi tidak menghapus riwayat.

## Phase 8 --- Submission, Review & Revision

-   [ ] P8-01 Aturan kelengkapan jurnal.
-   [ ] P8-02 Validasi kesiapan submit di backend.
-   [ ] P8-03 Endpoint submit.
-   [ ] P8-04 Kunci versi kiriman.
-   [ ] P8-05 Antrean review.
-   [ ] P8-06 Batasi antrean ke guru piket yang ditugaskan.
-   [ ] P8-07 Approve.
-   [ ] P8-08 Request revision.
-   [ ] P8-09 Reject dengan alasan wajib.
-   [ ] P8-10 Riwayat review/revisi.
-   [ ] P8-11 Resubmit.
-   [ ] P8-12 Pastikan siswa tidak harus menunggu approval.
-   [ ] P8-13 Test semua transisi state machine.

**Acceptance:** submit hanya jika syarat terpenuhi; versi terkunci;
hanya piket yang ditugaskan dapat review; revisi memiliki riwayat;
SUBMITTED berbeda dari belum dikirim; siswa boleh pulang setelah submit.

## Phase 9 --- Notifications & Audit

-   [ ] P9-01 Model notifikasi.
-   [ ] P9-02 Notifikasi jurnal masuk ke guru piket.
-   [ ] P9-03 Notifikasi revisi ke petugas.
-   [ ] P9-04 Notifikasi approval/rejection.
-   [ ] P9-05 Pengingat sesi guru yang belum diisi.
-   [ ] P9-06 Audit log tindakan penting.
-   [ ] P9-07 Tampilan riwayat aktivitas.
-   [ ] P9-08 Test notifikasi/audit.

**Acceptance:** notifikasi tidak menjadi sumber status; kegagalan
notifikasi tidak membatalkan submit; tindakan penting dapat ditelusuri.

## Phase 10 --- Mobile UI

-   [ ] P10-01 Fondasi app dan navigasi.
-   [ ] P10-02 Login.
-   [ ] P10-03 Dashboard per role.
-   [ ] P10-04 Jadwal harian.
-   [ ] P10-05 Jurnal harian.
-   [ ] P10-06 Form sesi guru.
-   [ ] P10-07 Form kehadiran.
-   [ ] P10-09 Kelengkapan dan submit petugas.
-   [ ] P10-10 Antrean review guru piket.
-   [ ] P10-11 Revisi dan riwayat.
-   [ ] P10-12 Loading/error/empty/offline states.
-   [ ] P10-13 Test beberapa ukuran layar Android.

**Acceptance:** alur utama berjalan dari HP; UI sesuai role; semua
tindakan divalidasi backend; form memiliki feedback dan tidak kehilangan
draft tanpa sengaja.

## Phase 11 --- Admin Dashboard

-   [ ] P11-01 Konfirmasi cakupan admin web.
-   [ ] P11-02 Login dan permission admin.
-   [ ] P11-03 CRUD kelas/siswa/guru/mapel.
-   [ ] P11-04 Editor jadwal mingguan.
-   [ ] P11-05 Editor pengecualian jadwal.
-   [ ] P11-06 Penugasan petugas kelas.
-   [ ] P11-07 Penugasan guru piket.
-   [ ] P11-08 Rekap jurnal.

**Acceptance:** admin dapat mengelola data/jadwal tanpa mengubah
database secara manual.

## Phase 12 --- Reports, QA & Deployment

-   [ ] P12-01 Rekap jurnal per tanggal/kelas.
-   [ ] P12-02 Rekap kehadiran.
-   [ ] P12-03 Rekap waktu aktual KBM.
-   [ ] P12-04 Ekspor CSV/Excel/PDF sesuai kebutuhan.
-   [ ] P12-05 Integration test satu hari sekolah.
-   [ ] P12-06 Test role dan akses tidak sah.
-   [ ] P12-07 Test aturan Senin/Jumat/istirahat.
-   [ ] P12-08 Test revisi dan audit trail.
-   [ ] P12-09 Backup dan restore.
-   [ ] P12-10 Dokumentasi instalasi/deployment.
-   [ ] P12-11 Uji data simulasi.
-   [ ] P12-12 Uji coba terbatas di sekolah setelah izin.

**Acceptance:** alur inti lulus integration test; backup dapat
dipulihkan; deployment terdokumentasi; tidak ada akses lintas role yang
tidak sah.

## Fitur setelah MVP

-   [ ] Push notification FCM.
-   [ ] Tautan WhatsApp dengan pesan otomatis yang disiapkan, tetapi
    dikirim atas tindakan pengguna.
-   [ ] Offline draft dan sinkronisasi.
-   [ ] Analitik lanjutan.
-   [ ] Integrasi sistem akademik lain.

------------------------------------------------------------------------

# 14. Definition of Done

Fitur selesai hanya jika: 1. Business rule diterapkan. 2. Backend
validation dan authorization tersedia. 3. Migration tersedia jika skema
berubah. 4. API request/response terdokumentasi. 5. Unit test relevan
lulus. 6. Integration test relevan lulus. 7. Error handling tersedia. 8.
Audit tersedia untuk perubahan penting. 9. UI memiliki
loading/success/error/empty states jika relevan. 10. Langkah manual test
ditulis. 11. Dokumentasi diperbarui. 12. Tidak ada regresi pada fitur
yang sudah selesai.

------------------------------------------------------------------------

# 15. Open Decisions --- Jangan Diasumsikan

  -----------------------------------------------------------------------
  ID                      Pertanyaan              Dampak
  ----------------------- ----------------------- -----------------------
  OD-01                   Android memakai Flutter Frontend
                          atau Kivy?              

  OD-02                   Admin web masuk MVP?    Scope frontend

  OD-03                   Istirahat berlaku sama  Schedule engine
                          pada Jumat/hari khusus? 

  OD-04                   Bagaimana petugas       Permission/assignment
                          pengganti saat petugas  
                          utama absen?            

  OD-05                   Apa arti resmi kode     Validasi/laporan
                          kehadiran H/I/S/D?      

  OD-06                   Siapa yang boleh        Workflow
                          mengoreksi kehadiran    
                          setelah sesi selesai?   

  OD-08                   Ada batas waktu         Reminder/escalation
                          submit/verifikasi?      

  OD-09                   Bagaimana koreksi       Audit/workflow
                          jurnal yang sudah       
                          disetujui?              

  OD-10                   Apa definisi resmi      Pencatatan waktu
                          waktu aktual?           

  OD-11                   Apakah ada kalender     Kalender
                          akademik/hari libur     
                          untuk diimpor?          

  OD-12                   Apakah petugas kelas    Privasi
                          boleh melihat detail    
                          kehadiran atau hanya    
                          status kelengkapan?     
  -----------------------------------------------------------------------

Jangan menjawab open decisions dengan dugaan. Catat keputusan baru di
`docs/requirements/BUSINESS_RULES.md` atau ADR.

------------------------------------------------------------------------

# 16. Skenario Uji Penerimaan

**A. Hari normal** - Jadwal sudah tersedia. - Guru mengisi materi,
kehadiran, dan waktu aktual. - Petugas mengirim jurnal. - Guru piket
menyetujui. - Aktor dan timestamp tercatat.

**B. Dua JP berurutan** - Guru membuat satu sesi dua JP. - Sistem
memvalidasi urutan. - JP tidak dipakai sesi lain. - Jurnal menampilkan
cakupan kedua JP.

**C. Guru tidak hadir** - Tidak ada alur pelaporan atau penggantian guru di aplikasi. - Sesi hanya dicatat oleh guru yang ditetapkan pada jadwal.

**D. Belum diverifikasi saat siswa pulang** - Petugas mengirim jurnal. -
Status menjadi `SUBMITTED`. - Piket belum memeriksa. - Sistem
menampilkan "sudah dikirim, menunggu verifikasi". - Tidak ada aturan
yang menahan siswa pulang.

**E. Revisi** - Piket meminta revisi dengan catatan. - Petugas menerima
notifikasi. - Perbaikan menjadi versi baru. - Riwayat lama tersimpan. -
Jurnal masuk antrean review kembali.

**F. Jadwal khusus** - Senin JP 1 tampil sebagai Apel. - Jumat dua JP
pertama tampil sebagai Kokurikuler. - Istirahat bukan sesi pelajaran. -
`FREE` tidak mewajibkan jurnal guru. - Perubahan tanggal tidak mengubah
jurnal historis.

**G. Akses tidak sah** - Petugas mencoba mengubah kehadiran melalui API:
ditolak. - Guru non-pengajar mencoba mengubah sesi: ditolak. - Guru
non-piket membuka antrean verifikasi: ditolak.

------------------------------------------------------------------------

# 17. Cara Memulai Sesi Coding

1.  Baca dokumen ini.
2.  Tanyakan apakah repository sudah ada atau perlu dibuat.
3.  Periksa struktur dan file aktual sebelum mengubah apa pun.
4.  Jangan mengasumsikan dependency/framework sudah terpasang.
5.  Selesaikan Phase 0 untuk keputusan yang memengaruhi arsitektur.
6.  Buat SRS, business rules, ERD, API contract, dan state machine.
7.  Mulai Phase 1 setelah spesifikasi disetujui.
8.  Selesaikan satu fitur sampai dapat diuji.
9.  Jalankan tes otomatis dan berikan langkah tes manual.
10. Berhenti pada batas task besar dan minta konfirmasi sebelum
    melanjutkan.

**Target pertama bukan membuat banyak halaman. Target pertama adalah
membangun alur jurnal yang benar, aman, dapat diaudit, dan sesuai proses
nyata sekolah.**

## Ringkasan untuk AI coding assistant

JejakKBM adalah aplikasi jurnal KBM digital mobile-first dengan backend
Python FastAPI dan PostgreSQL. Administrator mengelola kelas, akun,
jadwal JP, pengecualian jadwal, dan penugasan guru piket. Guru pengajar
mengisi materi, kehadiran siswa, dan waktu aktual; hanya guru pengajar
yang boleh mengisi kehadiran. JP berurutan dapat digabung menjadi satu
sesi jika pembelajaran berkelanjutan. Setiap kelas memiliki satu petugas
jurnal utama yang melengkapi bagian kewenangannya dan mengirim jurnal
harian. Guru piket memverifikasi melalui antrean. Jurnal yang sudah
dikirim dianggap terkumpul walaupun belum diverifikasi, sehingga siswa
tidak harus menunggu persetujuan untuk pulang. Jadwal harus mendukung
apel Senin JP 1, kokurikuler Jumat dua JP pertama, istirahat, dan jam
kosong sebagai slot khusus. Semua tindakan penting harus memiliki audit
trail. Implementasikan bertahap berdasarkan task list; jangan mengarang
kebijakan yang belum diputuskan; jangan menandai fitur selesai sebelum
diuji.


---

# 16. Keputusan dan Implementasi Terbaru (2026-11-23)

## Ketidakhadiran guru

- Aplikasi tidak menyediakan tabel, endpoint, atau tampilan untuk laporan ketidakhadiran dan guru pengganti.
- Sesi hanya dapat dibuat oleh guru yang ditetapkan pada jadwal.

## Notifikasi dalam aplikasi

- Jurnal dikirim atau dikirim ulang: notifikasi diberikan kepada guru piket yang terdaftar pada tanggal jurnal.
- Jurnal diminta revisi, disetujui, atau ditolak: notifikasi diberikan kepada petugas kelas pemilik jurnal.
- Notifikasi memiliki status sudah/belum dibaca dan disimpan di database.
- Push notification HP belum termasuk implementasi backend ini.
- Selama login belum dibuat, endpoint notifikasi menggunakan `user_id` sebagai identitas sementara untuk pengembangan lokal.

## Update 2026-11-23 ? GUI Python Flet

- GUI tidak menggunakan file HTML/CSS/JavaScript buatan project. Implementasi GUI berada di `frontend/app.py` menggunakan Python + Flet.
- Flet menampilkan aplikasi melalui browser (Flutter Web yang dikelola Flet); kode antarmuka yang ditulis dalam project tetap Python.
- FastAPI tetap backend API di port 8000 dan SQLite tetap database. Flet berjalan terpisah di port 8550 dan memanggil API dengan HTTPX.
- FastAPI dipatok `>=0.115,<0.120` karena Flet Web 0.86.5 masih menggunakan argumen `openapi_prefix` yang tidak tersedia pada FastAPI versi terbaru.
- Menjalankan backend dari root project: `python -m uvicorn app.main:app --app-dir backend --reload`.
- Menjalankan GUI dari root project di terminal kedua: `python -m frontend.app`.
- GUI dibuka di `http://127.0.0.1:8550/JejakKBM`; dokumentasi API di `http://127.0.0.1:8000/docs`.
- GUI awal menyediakan login/bootstrap admin, pengelolaan akun dan kelas, pembuatan siswa, penetapan petugas kelas dan periodenya, pembuatan mata pelajaran serta slot jadwal, penugasan guru ke slot, jadwal guru piket, pembuatan dan pengiriman jurnal, inbox pemeriksaan guru piket, pembuatan sesi pembelajaran, input absensi per siswa, dan notifikasi.
- Pengujian backend setelah migrasi GUI: 112 passed, 1 warning. Endpoint Flet Web mengembalikan HTTP 200; endpoint `/health` backend juga HTTP 200.
- GUI masih perlu uji manual melalui browser, terutama rangkaian setup admin -> jurnal petugas kelas -> sesi dan absensi guru -> review guru piket. Beberapa input memakai ID hasil pembuatan data agar alur tetap sederhana. Jangan menganggap seluruh alur GUI sudah selesai hanya karena backend tests lulus.

## Redesign Update — Class Roster Attendance (2026-11-23)

- New class creation through `POST /classes/create-with-officer` now creates the class, one class-officer account, its assignment/period, and an anonymous class roster in one transaction.
- `roster_size` is configurable from 1–60 and defaults to 40. The admin GUI asks for the number of attendance numbers when creating the class.
- Username for the officer is generated from the class name using the `petugas_<class_slug>` convention.
- New `ClassRosterNumber` records contain only `class_id`, `attendance_number`, and `is_active`. No student name or NIS is required for attendance.
- New `ClassAttendanceRecord` records store attendance by session, JP, class, attendance number, teacher, and status. Legacy `Student` and `AttendanceRecord` tables remain for backward compatibility and historical records; do not drop them until a deliberate migration is designed.
- New endpoints:
  - `GET /classes/{class_id}/roster`
  - `PUT /classes/{class_id}/roster` with `roster_size`
  - `GET /journal-sessions/{session_id}/class-attendance`
  - `POST /journal-sessions/{session_id}/class-attendance`
- Attendance completeness and journal submission use the anonymous class roster when configured; otherwise they fall back to legacy student records.
- Teacher GUI attendance input now displays attendance numbers instead of student names and submits to the new class-attendance endpoint.
- Existing DB startup uses SQLAlchemy `create_all`, which creates the new tables without dropping old tables. Existing classes without a roster get a default 40-number roster when the roster endpoint is first requested.

## Update 2026-11-23 — Rekap Matriks dan Deteksi JP Guru

- Endpoint `GET /reports/class-attendance-matrix?class_id=...&start_date=...&end_date=...` menampilkan rekap nomor absen per tanggal untuk kelas yang dipilih.
- Kode matriks: H=Hadir, S=Sakit, I=Izin, D=Dispensasi, A=Alpa, -=belum ada catatan. Jika satu nomor memiliki beberapa catatan JP pada tanggal yang sama, matriks menampilkan status non-hadir dengan prioritas tertinggi (Alpa, Sakit, Dispensasi, Izin, Hadir).
- Status `DISPENSED` ditambahkan khusus pada alur absensi nomor absen; tabel lama tidak diubah.
- Dashboard kelas menghitung catatan dari `ClassAttendanceRecord` terlebih dahulu, lalu fallback ke `AttendanceRecord` lama bila sesi belum memakai roster anonim.
- Endpoint `GET /teachers/me/current-schedule` mengembalikan tanggal/jam WIB (`Asia/Jakarta`), slot guru hari ini, mapel, kelas, JP, dan status CURRENT/UPCOMING/FINISHED, serta jurnal/sesi terkait jika sudah ada.
- GUI admin memiliki bagian Rekap absensi per nomor absen; GUI guru menampilkan jadwal mengajar hari ini dan JP yang sedang berlangsung.
- Catatan: deteksi JP sudah membaca waktu server WIB saat endpoint dipanggil atau saat tombol perbarui ditekan. Pembaruan otomatis berkala belum dibuat. Pembuatan sesi guru masih menggunakan alur jurnal yang sudah ada; integrasi sekali klik dari JP aktif menjadi task berikutnya.
- Verifikasi: compileall, import Flet, tes matriks, tes jadwal WIB, dan seluruh test suite.

## Update 2026-11-23 — Quick Start Sesi Guru

- Added `POST /teachers/me/current-session` for teachers. It accepts a schedule slot ID and lesson material, optionally actual start/end times.
- The endpoint verifies the logged-in teacher owns the slot, the slot is a LESSON slot for the current weekday, and the subject assignment exists.
- It finds the active class-officer period and automatically creates today's DRAFT journal when missing. The journal is attributed to that class's active officer.
- It then creates a session for the single assigned slot using the existing session validation and audit logic.
- Teacher GUI now has a quick-start panel under today's WIB schedule: the teacher sees the active class/subject/JP, enters material and (optionally) actual times, then starts/saves the session without selecting a journal or mapel.
- The previous manual journal/session form remains as a fallback for consecutive JP grouping and older workflows. Attendance entry remains available through the existing session attendance section.
- Verification: compileall, Flet import, all tests (126 passed, 1 dependency deprecation warning), git diff --check.
- Remaining: manual browser interaction; periodic automatic refresh; make the attendance form auto-follow the newly created quick session; manual browser interaction remains to be tested.

## Update 2026-11-23 — Absensi Langsung Setelah Quick Start Guru

- Teacher quick-start flow in `frontend/app.py` now keeps the newly created session ID and its active schedule slot in local page state.
- After `POST /teachers/me/current-session` succeeds, the GUI immediately loads the anonymous class roster using `GET /classes/{class_id}/roster` and existing records using `GET /journal-sessions/{session_id}/class-attendance`.
- The attendance form appears directly below the quick-start panel, showing the class and JP, recorded count, and only active attendance numbers that have not yet been submitted for that JP.
- The teacher selects H/S/I/D/A status per remaining number and saves with `POST /journal-sessions/{session_id}/class-attendance`; after saving, the form reloads and shows the updated recorded count.
- The quick attendance state retains the original slot details so it can refresh after the scheduled JP ends; it does not depend on the current-slot detector still returning an active slot.
- The older manual journal/session/attendance flow remains available for grouped consecutive JP sessions and fallback use.
- Verification after this GUI change: Python compileall passed, Flet import passed, backend tests 126 passed with 1 dependency deprecation warning, and `git diff --check` passed.
- GUI still requires manual browser interaction. In particular, verify the complete teacher flow with a real test class/teacher and confirm that the attendance records appear in the class dashboard/matrix.


## Update 2026-11-26 — Refresh Otomatis Jadwal Guru

- Jadwal mengajar pada dashboard guru sekarang diperbarui otomatis setiap 30 detik melalui `page.run_task` Flet.
- Request API untuk refresh otomatis dijalankan menggunakan `asyncio.to_thread` agar request HTTP sinkron tidak menahan event loop UI.
- Tombol `Perbarui jadwal sekarang` tetap tersedia untuk refresh manual.
- Jika refresh otomatis gagal, UI menampilkan status bahwa pembaruan gagal tanpa memunculkan snackbar berulang setiap interval. Pengguna masih dapat mencoba refresh manual.
- Task refresh berhenti ketika token login dikosongkan saat logout.
- Perubahan hanya menyentuh frontend dan dokumentasi; tidak ada perubahan skema database atau endpoint backend.
- Verifikasi: compileall berhasil, import Flet 0.86.5 berhasil, seluruh 135 test lulus, dan `git diff --check` berhasil.
- Uji manual yang masih diperlukan: login sebagai guru, biarkan dashboard terbuka melewati pergantian JP, pastikan label CURRENT/UPCOMING/FINISHED berubah tanpa menekan tombol, lalu logout dan pastikan tidak ada pembaruan lanjutan.

## 2026-11-29 — Perbaikan startup Flet dan FilePicker

- Penyebab URL browser tidak konsisten: `ft.run()` sebelumnya memakai `host="0.0.0.0"`. Untuk mode pengujian lokal, host diubah menjadi `127.0.0.1`; `0.0.0.0` bukan alamat tujuan browser. Akses LAN/Android perlu konfigurasi host terpisah pada track deployment.
- Penyebab `Unknown control: FilePicker`: pada Flet 0.86.5, `FilePicker` adalah `Service` dan harus didaftarkan pada `page.services`, bukan `page.overlay`. Frontend sekarang membuat satu instance di `main()` dan menggunakan ulang untuk ekspor matriks absensi serta laporan KBM.
- Perintah PowerShell README distandardisasi untuk memakai `& ".\.venv\Scripts\python.exe"` secara langsung; aktivasi `Activate.ps1` tidak diperlukan.
- Ditambahkan `backend/tests/test_frontend_startup.py` untuk memastikan startup UI membangun layar login dan FilePicker terdaftar sebagai service, bukan control.
- Verifikasi: compileall berhasil; frontend HTTP smoke test `GET /JejakKBM` menghasilkan HTTP 200; test suite 137 passed, 1 dependency deprecation warning; `git diff --check` lulus.
- Status manual: browser/GUI dan alur simpan file melalui FilePicker tetap perlu diverifikasi langsung oleh pengguna. Smoke test HTTP tidak membuktikan seluruh interaksi browser.


## Catatan sesi — investigasi jadwal dan lokasi database (29 November 2026)

- Investigasi log pembuatan jadwal menemukan respons HTTP 409 berasal dari validasi konflik jadwal: overlap waktu pada kelas/hari yang sama, atau duplikasi `slot_order`/`jp_number` pada kelas/hari yang sama. Nomor JP yang sama pada hari berbeda memang diperbolehkan.
- Form jadwal frontend sebelumnya selalu memulai `slot_order=1` dan `jp_number=1`; ketika slot pertama untuk hari tersebut sudah dibuat, submit berikutnya dengan nilai sama akan ditolak 409. API client sudah menampilkan detail error backend.
- Database aktif ditemukan pada root proyek: `JejakKBM/jejak_kbm.db`. Kelas `MVP` ID 7 memiliki JP1 Monday (slot 6), Tuesday (slot 7), Wednesday (slot 8), dan Saturday (slot 9). Data Monday tidak hilang. Log yang diserahkan menunjukkan GET untuk Wednesday dan Saturday, bukan Monday.
- Pencarian rekursif menemukan satu file `jejak_kbm.db` di proyek pada saat pemeriksaan.
- `backend/app/database.py` diperbaiki agar path database ditentukan dari lokasi source code dan selalu menunjuk ke root proyek, tidak bergantung pada current working directory terminal. Ini mencegah database kedua tercipta jika backend dijalankan dari folder berbeda.
- README menjelaskan lokasi file database dan cara melihatnya menggunakan DB Browser for SQLite.
- Tes baru memastikan database path konsisten. Verifikasi terakhir: compileall lulus, pytest 140 passed dengan 1 deprecation warning, dan git diff --check lulus.
- Tidak ada data jadwal atau record database yang diubah selama investigasi/perbaikan ini. Tidak ada commit/push.


## Catatan sesi — mode pengembangan otomatis dan Track A1.4 (29 November 2026)

- Aturan kerja diperbarui: ketika user mengetik `lanjut`, lanjut ke langkah berikutnya tanpa meminta konfirmasi checklist manual. Gunakan Remote Desktop Commander untuk pemeriksaan source, menjalankan server/test, API integration test, dan database bila memungkinkan. Jangan mengklaim GUI/Android manual test jika tidak benar-benar dilakukan.
- Pemeriksaan menemukan pengujian review/piket sudah ada untuk beberapa bagian, tetapi belum ada satu tes end-to-end yang menggabungkan alur absensi roster anonim terbaru, submit, duty inbox, approve, riwayat, dan notifikasi.
- Ditambahkan `test_end_to_end_anonymous_attendance_submit_and_duty_approval` ke `backend/tests/test_api.py`. Test mencakup sesi dua JP berurutan, roster anonim tiga nomor, enam catatan absensi untuk dua JP, completeness per JP, penugasan guru piket, submit, inbox, approve, notifikasi, dan riwayat review.
- Tes awal menemukan bahwa endpoint attendance completeness mengembalikan list `AttendanceCompletenessResponse` per JP, bukan object dengan `is_complete`. Assertion test disesuaikan dengan kontrak API yang benar; production code tidak diubah.
- Ditingkatkan helper frontend `suggest_next_schedule_values(slots)`: menghitung urutan slot, JP, dan waktu berikutnya. Form jadwal sekarang memperbarui saran saat kelas/hari berubah dan setelah slot berhasil dibuat; validasi bentrok sebelum POST tetap aktif. Ini mengurangi 409 akibat default nilai yang berulang.
- Ditambahkan dua tes untuk helper saran jadwal (hari kosong dan slot pelajaran + istirahat + pelajaran).
- Verifikasi terakhir: compileall lulus; targeted tests 3 passed; full pytest 142 passed dengan satu deprecation warning Starlette/AnyIO; git diff --check lulus.
- Tidak ada commit/push. Database produksi/lokal tidak dimutasi oleh tes karena API tests menggunakan SQLite in-memory.


## Catatan sesi — Track B1 audit frontend operasional (29 November 2026)

- Membaca ulang `frontend/app.py` (Flet), `frontend/api.py`, dan bagian autentikasi serta review backend.
- Temuan: helper frontend `load_data` selalu mengembalikan list kosong saat request gagal. Dua pemanggil menggunakan hasil sebagai dictionary (`/dashboard/daily` dan `/classes/{id}/daily-schedule`), sehingga error jaringan/backend dapat memicu error lanjutan `.get()` pada list. Helper kini menerima parameter `fallback`; dua endpoint object menggunakan `fallback={}`.
- Temuan: form petugas kelas dapat mencoba `int(None)` saat belum ada kelas yang dipilih. Ditambahkan validasi pilihan kelas dan tanggal sebelum POST.
- Temuan: tombol muat sesi pada alur input absensi memanggil API tanpa menangani error di callback. Kini error ditampilkan di form dan snackbar, UI tidak berhenti dengan exception tak tertangani.
- Temuan: perubahan kelas/hari pada pengaturan jadwal melakukan GET tanpa try/except. Kini kegagalan koneksi ditangani, menampilkan pesan gagal memuat jadwal, dan tidak melanjutkan proses saran slot dengan data palsu.
- Audit alur guru: quick-start, absensi anonim, refresh jadwal 30 detik, antrean piket, detail jurnal, dan aksi review sudah terhubung ke endpoint backend yang sesuai secara statis. Belum dilakukan interaksi browser/Android live.
- Verifikasi: compileall lulus; full pytest 142 passed, 1 deprecation warning; frontend import lulus; Flet terpasang versi 0.86.5; FilePicker class tersedia; git diff --check lulus.
- Satu percobaan perintah pemeriksaan versi awal gagal karena membaca atribut `ft.version.version` yang tidak tersedia; diganti `importlib.metadata.version('flet')` dan pemeriksaan frontend berhasil. Ini bukan kegagalan aplikasi.
- Tidak ada commit/push. File database aktif tidak dimodifikasi.


## Catatan sesi — Track B2 frontend integration (29 November 2026)

- Memeriksa kembali seluruh area frontend class officer, teacher, admin duty assignment, dan kontrak route terkait.
- Temuan penting: quick-start teacher membuat sesi lebih dahulu, lalu memuat roster dan catatan absensi. Jika GET roster gagal, sesi sudah tercipta tetapi sebelumnya tidak ada kontrol pemulihan yang jelas. Kini error ditampilkan, state sesi tetap disimpan, dan tombol `Muat ulang absensi` memungkinkan pemuatan ulang tanpa membuat sesi duplikat.
- Temuan penting: manual attendance form menggunakan `load_data` untuk roster dan catatan absensi. Helper tersebut mengubah error API menjadi list kosong, sehingga kegagalan jaringan berisiko tampak seperti roster kosong/semua absensi sudah selesai. Kini pemuatan roster dan catatan absensi menggunakan try/except eksplisit; bila gagal, UI menunjukkan pesan gagal dan instruksi mencoba ulang.
- Penugasan guru piket admin kini memvalidasi tanggal dan pilihan guru sebelum request. Daftar penugasan untuk tanggal terpilih ditampilkan, dapat dimuat ulang, dan otomatis diperbarui setelah penugasan berhasil.
- Ditambahkan UI integration tests memakai FakeApi dan FakePage:
  - class officer login, memuat kelas yang ditugaskan, dan membuat jurnal dengan class_id/officer_user_id yang tepat;
  - teacher login, quick-start membuat sesi, kegagalan GET roster ditampilkan, retry berhasil, dan absensi dikirim dengan slot_id/attendance number/status yang benar.
- Targeted frontend tests: 6 passed. Full test suite: 144 passed, 1 deprecation warning. Compileall, frontend import (Flet 0.86.5), FilePicker availability, dan git diff --check lulus.
- Test ini mensimulasikan callback Flet dan HTTP client, bukan interaksi browser/WebView native. Belum ada klaim uji manual visual.
- Tidak ada commit/push dan database aktif tidak disentuh.


## Catatan sesi — Track C1 audit autentikasi dan otorisasi (29 November 2026)

- Membaca ulang source aktual: `backend/app/auth.py`, `backend/app/models.py`, `backend/app/schemas.py`, route di `backend/app/main.py`, serta tes API.
- Autentikasi saat ini menggunakan PBKDF2-HMAC-SHA256 (310.000 iterasi) untuk password, token bertanda tangan HMAC-SHA256, masa berlaku 8 jam, serta `token_version` untuk invalidasi token.
- Pemeriksaan route menunjukkan admin-only untuk pengelolaan akun/kelas/jadwal/subjek/siswa/guru, duty roster, laporan, dan audit log. Teacher-only untuk jadwal dan quick-start guru serta inbox review. Endpoint jurnal/sesi/absensi menggunakan pemeriksaan kepemilikan dan assignment. Notifikasi membatasi akses ke pemilik akun.
- Review jurnal memvalidasi identitas token, role teacher, status aktif, dan penugasan piket sesuai tanggal jurnal. Pembuatan sesi memvalidasi guru yang login, assignment guru pada setiap slot, kelas/hari jurnal, mata pelajaran, dan urutan JP.
- Baseline sebelum tes baru: 144 passed, 1 deprecation warning.
- Menambahkan `test_deactivating_user_invalidates_existing_bearer_token`: login admin dengan token nyata, buat akun guru, set password, login guru, nonaktifkan akun melalui admin, lalu pastikan token lama ditolak (401) dan login berikutnya ditolak (401).
- Targeted test baru: 1 passed. Full suite: 145 passed, 1 deprecation warning. Compileall backend/frontend lulus dan `git diff --check` lulus.
- Tidak ditemukan bug otorisasi yang cukup terbukti untuk mengubah kode produksi pada sesi ini. Audit lanjutan masih perlu menguji IDOR lintas kelas dan seluruh endpoint mutasi, terutama jalur lama absensi siswa bernama versus jalur roster anonim.
- Tidak ada commit/push. Tes menggunakan database SQLite in-memory; database aktif tidak dimodifikasi.


## Catatan sesi — Track C2 IDOR jadwal harian (29 November 2026)

- Audit route menemukan `GET /classes/{class_id}/daily-schedule` hanya mewajibkan token valid, tetapi tidak memeriksa apakah pengguna terkait dengan kelas/tanggal yang diminta. Respons memuat jadwal, status jurnal, nama guru terjadwal, dan nama guru aktual.
- Memperbaiki endpoint agar memeriksa akses berdasarkan tanggal: admin diizinkan; petugas kelas harus memiliki periode penugasan aktif pada tanggal itu; guru harus mengajar kelas pada hari tersebut atau bertugas piket pada tanggal itu. Jika jurnal sudah ada, helper akses jurnal juga memverifikasi hubungan pengguna dengan jurnal.
- Menambahkan tes yang membuktikan guru yang tidak ditugaskan menerima 403, sedangkan guru pengajar sesi terkait menerima 200.
- Targeted tests: 2 passed. Full suite: 146 passed, 1 deprecation warning. Compileall backend/frontend dan `git diff --check` lulus.
- Audit statis lanjutan mengidentifikasi beberapa endpoint metadata jadwal/petugas yang masih dapat dibaca oleh semua akun terautentikasi (misalnya daftar slot dan petugas saat ini). Data tersebut perlu ditinjau dari sisi kebutuhan produk sebelum memperketatnya, karena frontend petugas kelas saat ini melakukan enumerasi kelas melalui endpoint petugas saat ini.
- Belum ada interaksi browser/Android live. Database aktif tidak dimodifikasi. Tidak ada commit/push.


## Catatan sesi — Track C3 pengujian IDOR dan batas mutasi (29 November 2026)

- Membaca ulang route aktual pada `backend/app/main.py`, model, dan fixture/tes `backend/tests/test_api.py` sebelum perubahan.
- Audit source menunjukkan batas yang diuji sudah diterapkan: pembuatan sesi memerlukan token guru yang sama dengan guru pengajar dan assignment pada seluruh slot; perubahan sesi/absensi membatasi guru pengajar sesi; review memerlukan guru aktif yang ditugaskan piket pada tanggal jurnal; notifikasi dibatasi ke penerima berdasarkan identitas token dan kepemilikan record.
- Menambahkan empat regression tests:
  - petugas kelas tidak dapat mengirim jurnal kelas lain dengan mengganti journal ID;
  - guru lain tidak dapat mengubah sesi atau absensi milik guru pengajar;
  - guru yang tidak mendapat tugas piket tidak dapat memeriksa jurnal yang sudah dikirim;
  - pengguna tidak dapat membaca atau menandai notifikasi milik akun lain.
- Pada iterasi awal, tiga tes gagal bukan karena endpoint menerima akses, melainkan karena assertion lanjutan mencoba membaca kembali resource menggunakan identitas pengguna yang memang tidak berhak. Assertion tersebut disederhanakan agar tes fokus pada respons penolakan akses; targeted tests kemudian lulus 4/4.
- Full regression: **150 passed**, 1 deprecation warning dari alias `anyio.abc.BlockingPortal` pada Starlette. `compileall -q backend frontend` lulus. `git diff --check` lulus; hanya ada peringatan normal Git mengenai konversi line ending LF ke CRLF.
- Tidak ada perubahan kode produksi pada Track C3 karena route yang diperiksa sudah memiliki pemeriksaan otorisasi yang sesuai. Tes menggunakan database SQLite in-memory; database aktif tidak disentuh. Tidak ada commit/push.
- Belum dilakukan pengujian manual visual di browser/Android.
- Berikutnya: Track D — audit UX/stabilitas Flet, mulai dari startup/login, navigasi per role, ukuran layar kecil, state/error handling, serta konsistensi frontend dengan endpoint aktual.


## Track D1 — Audit Frontend, Dependensi, dan Target Distribusi (2026-11-29)

### Keputusan UI/UX
- Gaya UI: modern semi-minimalis.
- Tema: light saja.
- Layout target: dashboard per role, navigasi jelas, ringkasan informatif, form dan tabel responsif.
- Target distribusi: Android APK dan Windows EXE.
- Tetap evaluasi Flet terlebih dahulu; jangan migrasi framework tanpa bukti kebutuhan.

### Hasil audit aktual
- Frontend saat ini berada di `frontend/app.py` (1783 baris) dan API client di `frontend/api.py`.
- UI saat ini masih berupa rangkaian panel vertikal yang ditambahkan langsung ke `page`; belum memiliki shell dashboard/navigasi modern. Login dan ringkasan role juga masih sederhana.
- Flet sudah diset ke `ThemeMode.LIGHT`, tetapi tema visual, hirarki informasi, navigasi, dan layout keseluruhan belum mencapai arah desain yang dipilih.
- API client memakai `JEJAKKBM_API_URL`, default `http://127.0.0.1:8000`. Ini cocok untuk pengembangan lokal, tetapi belum cukup untuk APK Android yang perlu mengakses backend di komputer/server lain.
- Entry point sekarang menjalankan Flet dengan `host=127.0.0.1`, port 8550, dan `WEB_BROWSER`; belum menjadi konfigurasi distribusi APK/EXE.
- `requirements.txt` saat audit: FastAPI, Uvicorn, SQLAlchemy, Flet, HTTPX, openpyxl, ReportLab. `requirements-dev.txt` menambahkan pytest.
- Environment aktual: Python 3.14.10, Flet 0.86.5, FastAPI 0.119.1, SQLAlchemy 2.1.9, HTTPX 0.28.1, openpyxl 3.1.5, ReportLab 4.5.1, pytest 9.2.0.
- `pip check`: tidak ditemukan dependency yang rusak.
- Flet CLI tersedia; versi Flet 0.86.5 dan Flutter 3.44.8 terdeteksi. Help CLI mengonfirmasi target build `apk` dan `windows` tersedia. Ini belum membuktikan toolchain Android/Windows siap atau aplikasi berhasil dibuild.
- `flet doctor` hanya menampilkan versi Flet/Flutter/Python dan OS; belum ada bukti Android SDK/JDK/emulator atau perangkat Android terkonfigurasi.

### Verifikasi sebelum redesign
- `pytest -q`: 150 passed, 1 deprecation warning dari Starlette/AnyIO.
- `compileall -q backend frontend`: lulus.
- Git status saat audit menunjukkan perubahan yang sudah ada sebelumnya pada `JEJAKKBM_PROJECT_CONTEXT.md`, `README.md`, `backend/app/database.py`, `backend/app/main.py`, `backend/tests/test_api.py`, `frontend/app.py`, serta dua test baru yang belum tracked. Jangan membuang atau menimpa perubahan tersebut.
- Audit ini belum mengubah kode aplikasi atau database.

### Risiko arsitektur distribusi yang harus diselesaikan
- APK tidak dapat memakai `127.0.0.1:8000` untuk mengakses backend di PC Windows. Konfigurasi API harus mendukung alamat server LAN atau server ter-host.
- EXE juga membutuhkan keputusan apakah backend berjalan sebagai layanan/server terpisah atau dikemas dan dijalankan bersama aplikasi desktop. Jangan menganggap satu proses GUI otomatis menyediakan API backend.
- SQLite saat ini cocok untuk pengembangan/satu server lokal; untuk pemakaian multi-perangkat, backend harus menjadi satu titik akses bersama. Jangan menaruh salinan database SQLite terpisah di tiap APK.
- Build APK/EXE baru dilakukan setelah konfigurasi API, entry point, metadata aplikasi, dan cara menjalankan backend ditetapkan serta diuji.

### Berikutnya
- Track D2: buat fondasi shell UI modern semi-minimalis (light), navigasi per role, komponen visual konsisten, dan responsive layout. Pertahankan endpoint, business logic, dan alur yang telah diuji.
- Track D3: rapikan halaman role satu per satu, dimulai dari alur utama dan dashboard; lanjutkan editor jadwal bergaya spreadsheet setelah fondasi UI stabil.
- Track D4/D5: regression UI dan evaluasi nyata sebelum mengunci Flet sebagai pilihan akhir.
- Track D6: siapkan konfigurasi backend/API untuk LAN/hosted, lalu uji build APK Android dan EXE Windows.

## Track D3 � Penyempurnaan dashboard role (2026-11-29)

Perubahan pada frontend:
- Menambahkan helper metric_card() untuk kartu angka ringkas yang dipakai lintas role.
- Dashboard admin kini menampilkan kartu Total kelas, Jurnal tercatat, Sudah dikirim, dan Belum membuat.
- Status jurnal admin dipisahkan menjadi Draft, Menunggu/revisi, Disetujui, dan Ditolak; daftar kelas yang belum membuat jurnal ditampilkan secara eksplisit.
- Navigasi desktop kembali memakai sidebar vertikal; layar kecil memakai dropdown pemilih halaman.
- Dashboard petugas kelas menampilkan total jurnal, draft, dan jurnal yang sudah dikirim.
- Tampilan jadwal guru diperjelas: JP aktif mendapat kartu sorotan, sedangkan slot hari ini ditampilkan sebagai baris jadwal terpisah.
- Tidak ada dependency baru dan tidak ada perubahan endpoint/backend/database.

Pengujian:
- Ditambahkan test frontend admin untuk metrik dashboard dan navigasi antarbagian.
- Test harness diarahkan ke bagian terkait sebelum menguji alur petugas kelas dan guru karena navigasi hanya menampilkan satu bagian pada satu waktu.
- pytest -q: 151 passed, 1 deprecation warning Starlette/AnyIO.
- compileall -q backend frontend: lulus.
- git diff --check: lulus; hanya peringatan konversi line ending.
- Git status terakhir menunjukkan perubahan pada frontend/app.py dan backend/tests/test_frontend_startup.py.
- Tidak ada commit/push. Tidak ada database yang diubah. Belum dilakukan uji visual manual di browser/Android.

Berikutnya:
- Lanjutkan penyusunan halaman admin yang padat menjadi kelompok yang lebih terarah, lalu perbaiki tampilan review guru piket dan daftar jurnal petugas kelas.
- Setelah itu masuk ke editor jadwal mingguan berbentuk grid seperti spreadsheet, dengan validasi bentrok sebelum penyimpanan.
- Build APK/EXE tetap menunggu keputusan dan pengujian arsitektur backend/API lintas perangkat.

### Track D3 lanjutan � Kartu jurnal dan antrean review (2026-11-29)

- Daftar jurnal petugas kelas kini menampilkan setiap jurnal dalam kartu terpisah berisi kelas, tanggal, status, nomor jurnal, tombol detail, dan tombol kirim untuk jurnal DRAFT.
- Antrean pemeriksaan guru piket kini memakai kartu per jurnal, menampilkan kelas, tanggal, status, nomor jurnal, tombol detail, kolom catatan, dan aksi Setujui/Minta revisi/Tolak.
- Tombol aksi dan endpoint tetap sama; perubahan hanya pada komposisi kontrol UI.
- Verifikasi setelah perubahan lanjutan: `pytest -q` menghasilkan 151 passed, 1 deprecation warning; `compileall` lulus; `git diff --check` lulus.
- Git status: JEJAKKBM_PROJECT_CONTEXT.md, backend/tests/test_frontend_startup.py, frontend/app.py berubah. Tidak ada commit/push.
- Belum ada uji visual live browser atau Android. Selanjutnya rapikan pengelompokan menu admin dan mulai rancangan grid jadwal mingguan.

## Track D4 — Pengelompokan navigasi (2026-11-29)

Perubahan:
- Sidebar desktop kini mengelompokkan menu admin ke Ringkasan, Pengguna, Data master, Jadwal, dan Laporan.
- Menu petugas kelas dikelompokkan menjadi Ringkasan, Jurnal, dan Pemberitahuan.
- Menu guru dikelompokkan menjadi Kegiatan mengajar, Pemeriksaan jurnal, dan Pemberitahuan.
- Tombol navigasi dan mekanisme pemilihan halaman tetap sama; grouping hanya menambah heading kategori.
- Tampilan mobile tetap memakai dropdown daftar halaman agar tidak mengambil terlalu banyak ruang layar.
- Tidak ada perubahan backend, API, skema database, atau dependency.

Verifikasi:
- Test frontend admin ditambah assertion untuk heading kategori.
- pytest -q: 151 passed, 1 deprecation warning Starlette/AnyIO.
- compileall -q backend frontend: lulus.
- git diff --check: awalnya menemukan satu baris kosong tambahan di EOF dokumen konteks; dinormalisasi sebelum pemeriksaan ulang.
- Tidak ada commit/push, dan database aktif tidak disentuh.
- Belum dilakukan pemeriksaan visual langsung di browser atau Android.

Berikutnya:
- Mulai rancangan editor jadwal mingguan berbentuk grid spreadsheet.
- Sebelum implementasi, pastikan kontrak API untuk daftar slot, perubahan slot, assignment mapel/guru, serta validasi konflik; utamakan penyimpanan yang tidak meninggalkan perubahan parsial.
- Setelah editor jadwal selesai, lanjutkan uji visual lintas ukuran layar dan konfigurasi backend/API lintas perangkat sebelum build APK/EXE.

## Track D5 — Editor jadwal mingguan (2026-11-29)

Implementasi awal editor jadwal spreadsheet:

- Backend menambahkan `GET /classes/{class_id}/schedule-week` untuk memuat slot satu minggu beserta ID/nama mapel dan guru.
- Backend menambahkan `PUT /classes/{class_id}/schedule-week` untuk menyimpan seluruh jadwal kelas dalam satu transaksi SQLAlchemy.
- Schema `ScheduleWeekUpdate` menerima slot existing (dengan ID) dan slot baru (tanpa ID), termasuk assignment guru dan mapel.
- Validasi backend mencakup ID slot harus milik kelas, ID tidak boleh duplikat, urutan slot dan nomor JP unik per hari, waktu tidak overlap, guru harus akun guru aktif, mapel harus ada, serta guru/mapel hanya boleh pada slot LESSON.
- Penyimpanan memakai satu commit. Slot yang sudah dirujuk jurnal tidak boleh diubah atau dihapus lewat bulk editor agar riwayat tetap konsisten. Slot yang dihapus dari draft juga dibersihkan assignment-nya.
- Endpoint GET memuat assignment secara batch, bukan query terpisah untuk setiap slot.
- Frontend menampilkan grid horizontal Senin–Sabtu. Slot dapat dipilih, dibuat, diedit, atau dihapus dari draft. Perubahan baru masuk database setelah validasi dan tombol Simpan seluruh jadwal.
- Tersedia salin/tempel slot ke hari lain dan duplikasi seluruh isi hari ke hari tujuan yang masih kosong.
- Modul `frontend/schedule_excel.py` menyediakan ekspor dan impor XLSX. Template membawa metadata ID kelas dan ID slot; mapel dipetakan lewat nama mapel, guru lewat username. Impor hanya mengubah draft, bukan database.
- Kontrol pembuatan slot dan assignment manual lama masih dipertahankan selama transisi; editor mingguan menjadi jalur utama yang baru.

Pengujian:
- Ditambahkan API tests untuk penyimpanan slot dan assignment, konflik overlap yang tidak mengubah data lama, duplikasi JP, dan perlindungan slot yang telah digunakan jurnal.
- Ditambahkan frontend tests untuk validator, penyimpanan draft, salin/tempel slot, dan duplikasi hari.
- Ditambahkan round-trip XLSX dan validasi ID kelas saat impor.
- `pytest -q`: 161 passed, 1 deprecation warning Starlette/AnyIO.
- `compileall -q backend frontend`: lulus.
- `git diff --check`: lulus; Git hanya memberi peringatan normalisasi line ending LF/CRLF.
- Tidak ada database aktif yang disentuh, tidak ada migration, tidak ada dependency baru, dan tidak ada commit/push.
- Belum dilakukan uji visual langsung di browser, Windows GUI, atau Android.

Batasan dan pekerjaan lanjutan:
- Impor Excel mengharapkan template ekspor JejakKBM dan kelas yang dipilih harus sama dengan metadata ID kelas di file.
- Duplikasi hari hanya menerima hari tujuan yang masih kosong; ini mencegah overwrite data yang sudah ada.
- File picker impor/ekspor XLSX belum diuji langsung pada browser/Windows/Android; baru fungsi konversi XLSX dan callback UI non-file diuji.
- Aturan khusus Senin (Apel), Jumat (Kokurikuler), serta jam istirahat belum dipaksakan oleh editor; perlu diputuskan/diterapkan konsisten pada schedule engine, bukan hanya UI.
- Berikutnya: uji visual dan manual file picker, periksa aturan hari khusus dan jam istirahat, lalu evaluasi apakah form slot satu-per-satu lama masih perlu dipertahankan atau bisa dipensiunkan setelah editor stabil.

## Track D5.1 — Aturan hari khusus dan konsolidasi editor (2026-11-29)

Perbaikan setelah audit editor mingguan:

- Validasi schema bulk jadwal sekarang menolak Senin JP 1 kecuali bertipe `ASSEMBLY` dengan waktu tepat 07:00–07:45.
- Jumat JP 1 dan JP 2, jika slotnya ada, wajib bertipe `COCURRICULAR`.
- Aturan yang sama diterapkan pada validator draft frontend agar kesalahan terlihat sebelum request dikirim.
- Slot baru otomatis memilih tipe `ASSEMBLY` untuk Senin JP 1, `COCURRICULAR` untuk Jumat JP 1–2, dan `LESSON` untuk JP reguler lainnya.
- Validator frontend sekarang memeriksa format jam HH:MM dan rentang jam 00:00–23:59 sebelum membandingkan bentrokan/durasi.
- Impor Excel menandai draft sebagai belum tersimpan.
- Reload, pergantian kelas, dan impor Excel sekarang diblokir jika draft masih dirty agar perubahan tidak hilang tanpa sengaja. Ada aksi eksplisit `Buang draft & muat ulang` untuk membuang draft.
- UI pembuatan slot satu-per-satu dan assignment mapel/guru yang lama dihapus dari navigasi admin. Editor mingguan menjadi satu jalur pengelolaan jadwal di UI; endpoint lama tetap dipertahankan untuk kompatibilitas API.
- Tes yang sebelumnya memakai Monday JP 1 sebagai pelajaran reguler disesuaikan ke hari biasa atau aturan Apel. Ditambahkan regression tests untuk aturan Senin/Jumat, tipe slot default, format waktu invalid, dan perlindungan draft dari reload tak sengaja.

Verifikasi akhir:
- `pytest -q`: **166 passed**, 1 deprecation warning Starlette/AnyIO.
- `compileall -q backend frontend`: lulus.
- `git diff --check`: lulus. Git hanya menampilkan peringatan normalisasi line ending LF/CRLF.
- Tidak ada perubahan database aktif, tidak ada migration, tidak ada dependency baru, dan tidak ada commit/push.
- Belum dilakukan uji visual langsung, uji native FilePicker impor/ekspor, atau build APK/EXE.

Catatan aturan yang belum diputuskan:
- Jam istirahat 10:00–10:15 dan 12:00–12:30 belum dipaksakan berdasarkan hari karena penerapannya pada Jumat/hari khusus belum dikonfirmasi.
- Validasi khusus Apel/Kokurikuler saat ini diterapkan pada endpoint bulk editor `PUT /classes/{class_id}/schedule-week`. Endpoint legacy per-slot masih ada untuk kompatibilitas dan tidak lagi ditampilkan di UI.
- Jadwal parsial tetap diizinkan: validator mengatur tipe/waktu untuk slot khusus yang dimasukkan, tetapi tidak memaksa admin membuat seluruh slot JP 1 dan JP 2 ketika mengisi jadwal bertahap.

Berikutnya:
- Uji langsung tampilan editor dan native file picker pada Windows, lalu uji layout ukuran HP.
- Setelah itu lanjutkan keputusan backend deployment/API URL lintas perangkat sebelum build APK/EXE.


## Track E1 — Windows EXE MVP build and smoke test (2026-11-29)

Fokus tahap ini adalah membuat build Windows yang bisa dijalankan untuk pengujian awal sebelum pekerjaan APK.

Implementasi/konfigurasi:
- Menambahkan entry point `desktop_runtime.py`: menyiapkan data pengguna, secret, database, menjalankan FastAPI pada loopback dengan port otomatis, lalu membuka GUI Flet native.
- Data runtime disimpan di `%LOCALAPPDATA%\\JejakKBM` (database, secret, launcher.log). Database proyek lama hanya disalin jika database tujuan belum ada; database sumber tidak dihapus.
- Menambahkan script `build_windows.ps1` untuk build Flet/PyInstaller mode `onedir`; seluruh folder `dist\\JejakKBM` wajib dipertahankan saat distribusi.
- Menambahkan PyInstaller ke `requirements-dev.txt`, mengabaikan artifact build di Git, dan mendokumentasikan cara build di README.
- Memperbaiki pencarian database lama saat frozen executable karena lokasi `__file__` berpindah ke folder runtime.
- Mematikan konfigurasi logging console bawaan Uvicorn (`log_config=None`) karena EXE windowed tidak memiliki stdout/stderr console.

Verifikasi:
- Automated tests terbaru: **171 passed, 1 deprecation warning** dari Starlette/AnyIO.
- `compileall -q backend frontend desktop_runtime.py`: lulus.
- `git diff --check`: exit code 0. Git hanya memberi warning normalisasi line ending LF/CRLF.
- Build ulang melalui `powershell -NoProfile -ExecutionPolicy Bypass -File .\\build_windows.ps1`: **berhasil**, PyInstaller menyelesaikan Analysis, PYZ, PKG, EXE, dan COLLECT.
- PyInstaller memperingatkan beberapa modul opsional/platform yang tidak terpasang (contoh driver database non-SQLite, trio, uvloop, modul Unix); tidak ada indikasi modul inti aplikasi hilang dari hasil warning. Runtime smoke test membuktikan FastAPI, SQLAlchemy, SQLite, HTTPX, Flet dapat diimpor dan berjalan.
- EXE final: `dist\\JejakKBM\\JejakKBM.exe`, versi produk 0.1.0, ukuran 18,165,773 byte, build 29 Nov 2026 18:38:29 WIB.
- Smoke test final memakai direktori `LOCALAPPDATA` sementara: proses launcher tetap hidup, DB/secret/log terbentuk, endpoint `/health` menjawab HTTP 200, dan proses Flet native membuat window dengan judul `JejakKBM` serta window handle valid.
- Log menunjukkan `Flet app has started` dan `App session started`. Proses GUI uji ditutup setelah pemeriksaan; tidak ada proses Flet JejakKBM tertinggal.
- Database proyek asli tidak disentuh. Tidak ada commit/push.

Batas verifikasi:
- Screenshot native window berhasil diperiksa: layar login JejakKBM benar-benar dirender, judul jendela benar, dan form menampilkan login serta setup administrator pertama. Ukuran jendela smoke test 1280x720; halaman mengaktifkan scroll AUTO sehingga bagian setup yang berada di bawah fold dapat digulir.
- Belum dilakukan interaksi klik login/bootstrap end-to-end atau pengujian seluruh halaman/role secara visual.
- Belum diuji alur aplikasi memakai data sekolah sungguhan. Smoke test memakai database sementara yang kosong.
- APK belum dikerjakan; perlu desain alamat backend lintas perangkat dan strategi deployment sebelum APK dapat terhubung ke server.

Status:
- **EXE MVP tersedia untuk pengujian awal** di `dist\\JejakKBM\\JejakKBM.exe`.
- Saat menjalankan atau membagikan aplikasi, gunakan seluruh folder `dist\\JejakKBM`, bukan hanya file EXE.
- Berikutnya: user melakukan uji alur utama dan melaporkan bug; setelah feedback EXE ditangani, baru lanjut rancangan/build APK.


## Track E2 — EXE connection guidance audit and rebuild (2026-11-29)

Audit lanjutan sebelum user testing:

- Menemukan pesan koneksi di frontend/api.py yang masih menyebut backend harus aktif pada port 8000. Ini tidak sesuai dengan EXE, karena launcher memilih port loopback secara otomatis.
- Memperbaiki kedua pesan error koneksi agar tidak mengasumsikan nomor port.
- Mengubah petunjuk layar login agar pengguna Windows diarahkan memeriksa launcher.log di %LOCALAPPDATA%\\JejakKBM jika koneksi gagal.
- Tidak ada perubahan fitur, skema database, atau data aplikasi.

Verifikasi:
- pytest -q: 171 passed, 1 deprecation warning Starlette/AnyIO.
- compileall -q backend frontend desktop_runtime.py: lulus.
- git diff --check: exit code 0; hanya warning normalisasi line ending.
- Build ulang build_windows.ps1: berhasil, exit code 0.
- EXE hasil rebuild: dist\\JejakKBM\\JejakKBM.exe, ukuran 18,165,843 byte, LastWriteTimeUtc 2026-11-29 11:47:12 (18:47:12 WIB).
- Smoke test memakai LOCALAPPDATA sementara: database runtime berhasil disiapkan di folder sementara; backend terpilih pada 127.0.0.1:62743; /health menjawab status ok dengan service jejak-kbm-api; log mencatat Flet app has started dan App session started.
- Pemeriksaan window pada smoke test ini tidak konklusif karena script memeriksa window handle proses launcher, bukan proses klien Flet. Jangan menganggap pemeriksaan window ini berhasil. Pemeriksaan visual native login screen dari Track E1 tetap menjadi verifikasi visual terakhir; perubahan E2 hanya berupa teks petunjuk.
- Folder data sementara dihapus setelah tes. Tidak ada proses aplikasi JejakKBM yang tertinggal; tidak ada database proyek asli yang disentuh.
- Tidak ada commit/push.

Status:
- Build EXE terbaru berhasil dan backend smoke test lulus.
- Login/bootstrap end-to-end dan interaksi seluruh fitur masih perlu diuji oleh pengguna.
- APK tetap ditunda sampai EXE memperoleh feedback dan arsitektur backend lintas perangkat ditentukan.


## Track E3 — Perbaikan scroll layout dashboard (2026-11-29)

Masukan pengguna: setelah login, dashboard admin dan menu terasa harus di-scroll jauh ke bawah; screenshot menunjukkan header/sidebar/konten tidak tertata dalam viewport.

Temuan kode:
- Root Page mengaktifkan `page.scroll = ft.ScrollMode.AUTO`, sementara `content_area` dan sidebar juga punya scroll masing-masing.
- Sidebar Column tidak memakai `expand=True`; Row dashboard memakai cross-axis START, sehingga tinggi panel tidak mengisi sisa tinggi jendela secara konsisten.

Perbaikan frontend:
- Root page scroll dinonaktifkan (`page.scroll = None`) agar halaman tidak ikut memanjang.
- Scroll tetap berada di area konten dan sidebar masing-masing.
- Sidebar Column memakai `expand=True`.
- Dashboard Row memakai `CrossAxisAlignment.STRETCH` agar panel sidebar dan konten mengisi tinggi viewport yang tersedia.
- Tidak ada perubahan API, database, fitur bisnis, atau dependency.

Verifikasi:
- `pytest -q`: 171 passed, 1 deprecation warning.
- `compileall -q backend frontend desktop_runtime.py`: lulus.
- `git diff --check`: exit code 0.
- Build ke folder dist standar sempat gagal pada tahap COLLECT karena EXE lama masih berjalan dan mengunci file `.pyd` di `dist\\JejakKBM`. Proses tersebut adalah instance aplikasi pengguna (PID 15636); tidak dihentikan agar sesi/data pengguna tidak terganggu.
- Untuk menghindari overwrite file yang sedang digunakan, build berhasil dibuat ke folder terpisah `dist_layoutfix\\JejakKBM\\JejakKBM.exe`.
- Smoke test build baru dengan LOCALAPPDATA sementara: backend `/health` = ok, Flet started = True, App session started = True; proses smoke test ditutup dan folder data sementara dibersihkan.
- Belum ada screenshot visual setelah perbaikan scroll. Pengguna harus menutup instance lama sebelum menjalankan build baru agar dua versi tidak berjalan bersamaan dan mengakses database yang sama.
- Database proyek dan sesi EXE lama pengguna tidak disentuh. Tidak ada commit/push.

Status:
- Build perbaikan tersedia di `dist_layoutfix\\JejakKBM\\JejakKBM.exe` beserta seluruh foldernya.
- Setelah pengguna menutup aplikasi lama, jalankan EXE dari folder `dist_layoutfix\\JejakKBM`. Uji ulang apakah header tetap di tempat dan hanya sidebar/konten yang scroll.


## Track E4 — Root layout correction after blank dashboard (2026-11-29)

User tested Track E3 and reported that dashboard content became blank/grey and could not be scrolled. Screenshot shows app header/name still visible but the entire body area is an empty grey region.

Root cause analysis:
- Track E3 disabled `page.scroll` and attempted to let an expanding Row fill the available space, but the dashboard still added header, divider, and body as separate root page controls.
- In this Flet layout, the body did not receive a reliable bounded height from the root, so nested scrollable controls had no usable viewport. The prior claim that per-panel scrolling was already fixed was premature and incorrect.

Correction:
- Rebuilt the authenticated dashboard as one root `ft.Column([header, divider, body], expand=True)`.
- Desktop body is an expanding Row with independently scrollable sidebar and content panel.
- Sidebar container now also expands vertically.
- Mobile body is a Column containing the section selector and expanding content panel.
- Root `page.scroll` remains disabled; scroll is intended to happen only inside sidebar/content panels.
- No API/database/schema/feature/dependency changes.

Verification:
- Full tests: 171 passed, 1 Starlette/AnyIO deprecation warning.
- compileall passed.
- git diff --check passed (only line-ending warnings).
- New build completed successfully in `dist_layoutfix2\\JejakKBM\\JejakKBM.exe` (18,165,931 bytes; 2026-11-29 19:07:44 local time).
- Smoke test with temporary LOCALAPPDATA: backend health `ok`, Flet app started, app session started; exit code 0; temporary data removed.
- Visual verification of the new root layout is still pending user test. Do not claim scroll UX is confirmed until screenshot/user feedback.
- Previous `dist_layoutfix` build is superseded. Do not ask user to use it.
- Existing project DB not modified; no commits/pushes.

## Cleanup policy clarification

Do not defer cleanup to a blind final deletion pass. Maintain a tracked classification of files as runtime-required, source-required, tests/dev-only, build artifacts, generated/temp, or confirmed-unused. Before deleting any candidate, inspect imports, build spec, packaging data, tests, and documentation references. Keep uncertain files until proven unused. Delete only confirmed-unused files and generated artifacts that can be safely regenerated; never delete the active database, user data, migrations, or backups as part of source cleanup. Cleanup is a separate audited track after EXE runtime is stable, not a substitute for fixing functional bugs.


## Track E5 — Dashboard viewport bounded-height correction (2026-11-29)

User tested `dist_layoutfix2` and reported the body remained a blank grey panel while the header rendered. Screenshot confirms dashboard body was not visible.

Diagnosis from user's active `%LOCALAPPDATA%\\JejakKBM\\launcher.log`:
- Backend started successfully.
- Login returned HTTP 200.
- Admin dashboard, users, classes, subjects, and schedule requests returned HTTP 200.
- Flet app/session started successfully.
- Therefore the failure is in desktop UI rendering/layout, not API/data loading or login.

Changes in `frontend/app.py`:
- Removed the scrollable content Column's `expand=True`.
- Replaced the nested root Column/expanding Row layout with an explicit bounded-height dashboard body.
- Dashboard body height is computed from `page.height` (fallback 800) minus 180 px, with a 320 px minimum.
- Desktop sidebar and content panel receive explicit matching heights; their inner Columns own independent AUTO scrolling.
- Mobile content panel gets a bounded height below its section selector.
- Added `page.on_resize` handler to recalculate the body/panel heights when the window changes size.
- Header and divider remain outside the scrollable body.

Tests:
- Updated FakePage with `height=900` so layout construction is exercised in tests.
- Extended admin dashboard test to assert body viewport height, matching panel heights, and independent AUTO scroll on sidebar/content.
- Full suite: 171 passed, 1 Starlette/AnyIO deprecation warning.
- `compileall -q backend frontend desktop_runtime.py`: passed.
- `git diff --check`: passed; only normal LF/CRLF notices.

Build and smoke test:
- New build created successfully at `dist_layoutfix3\\JejakKBM\\JejakKBM.exe`.
- EXE size: 18,166,420 bytes; built 29 Nov 2026 19:16:14 local time.
- Smoke test with temporary LOCALAPPDATA: health=ok, Flet started=True, session started=True, exit code 0; temporary data removed.
- User's running `dist_layoutfix2` instance was not terminated. New build is in a separate folder to avoid locking/overwriting the running EXE.
- Visual verification of `dist_layoutfix3` remains pending user test. Do not claim dashboard rendering is fixed until confirmed from screenshot.
- Project DB untouched; no commit/push.


## Track E6 — Restore content expansion inside bounded viewport (2026-11-29)

User tested `dist_layoutfix3` under both Class Officer and Admin accounts. Both show the header/name/role correctly, but the entire dashboard body remains a uniform grey blank region. This confirms the issue is role-independent and in the shared dashboard layout, not a single role's data renderer.

Latest source inspection:
- `launcher.log` already showed login and all initial dashboard API requests return HTTP 200.
- `show_home()` creates all role-specific sections before building the shared `content_area`.
- `content_area` is a scrollable `ft.Column` placed inside `content_panel`, which now has an explicit fixed height.
- Track E5 had removed `expand=True` from `content_area` while adding an explicit height to its parent. That leaves the scrollable child without instructions to fill the bounded viewport.

Correction:
- Restored `expand=True` on `content_area`, now that its parent has an explicit height. This is deliberately different from E4: expansion is now constrained by a known viewport rather than an unbounded Row.
- Extended `test_admin_dashboard_shows_metrics_and_missing_classes` to assert the content column has AUTO scroll and `expand is True` inside a positive-height parent.
- No business logic, API, DB, or dependency changes.

Verification:
- 171 tests passed, 1 Starlette/AnyIO deprecation warning.
- compileall passed.
- git diff --check passed (only LF/CRLF notices).
- Fresh build successful: `dist_layoutfix4\\JejakKBM\\JejakKBM.exe`, 18,166,429 bytes, built 29 Nov 2026 19:21:05 local time.
- Isolated LOCALAPPDATA smoke test: backend health=ok, Flet started=True, session started=True, exit code 0; temp data removed.
- Important: the fix is still not visually verified by assistant. User must test this exact build. Do not state resolved until the dashboard content visibly appears and can scroll.
- No active DB touched, no commits/pushes.


## Track E7 — Root cause confirmed: header expanding spacer (2026-11-29)

The repeated grey dashboard was finally isolated using native Flet screenshots and a minimal layout probe.

Root cause:
- The shared dashboard header contained an unnecessary `ft.Container(expand=True)` between the identity Column and Logout button inside a Row.
- In the packaged desktop Flet layout this spacer consumed/warped the available layout space, leaving the dashboard body invisible behind a uniform grey region.
- Multiple old build folders/processes were not the cause. Process inspection showed one active JejakKBM launcher and one Flet child at a time during the controlled test.

Fixes in `frontend/app.py`:
- Removed the expanding spacer from the header Row. The existing `SPACE_BETWEEN` alignment is sufficient to position identity and Logout.
- Replaced direct `page.controls.clear()` calls with supported `page.clean()` for login/home screen replacement.
- Reduced metric-card width from 190 to 160 and bounded the metric Row width from the current page width, so cards wrap instead of clipping off the right edge.
- Temporary layout-probe and temporary dashboard-test code was removed after verification. Normal startup/login flow is restored.
- No backend, API, DB schema, business logic, or dependency changes.

Visual verification:
- Minimal native probe with the real header and a two-panel Row rendered both sidebar and content after removing the spacer.
- Complete Admin dashboard rendered in a native Flet desktop window using an isolated copy of the DB and a temporary test-only admin account.
- Screenshot showed the real sidebar navigation, Ringkasan hari ini, four metrics, journal status chips, and classes without journals.
- All initial dashboard API requests returned HTTP 200.
- Metric cards are now narrower and the metrics Row has an explicit responsive width to avoid horizontal clipping; this final width adjustment passed automated layout construction tests but has not yet had a separate post-adjustment visual screenshot.

Automated verification after cleanup of probe code:
- 171 passed, 1 Starlette/AnyIO deprecation warning.
- `compileall -q backend frontend desktop_runtime.py`: passed.
- `git diff --check`: passed; only normal LF/CRLF notices.
- Next: build final EXE and run isolated startup/health smoke test. User data and original project DB must remain untouched.
- No commits/pushes.


### Track E7 final packaged build result

- Final EXE rebuilt after removing all temporary probe/test branches.
- Path: `dist\\JejakKBM\\JejakKBM.exe`
- Size: 18,166,109 bytes; build timestamp 29 Nov 2026 20:21:19 local time.
- Automated checks: 171 passed, 1 Starlette/AnyIO deprecation warning; compileall passed; git diff --check passed.
- Packaged smoke test used a fresh isolated LOCALAPPDATA directory with an empty SQLite file (so the project DB was not copied or changed): database initialized, backend health HTTP 200, Flet started, session started, native login window rendered.
- Temporary smoke directory and app processes were cleaned afterward.
- Original project DB remained 241,664 bytes with last-write timestamp 29 Nov 2026 12:17:37; no test wrote to it.
- Source-level full Admin dashboard visual test was performed with a separate copied DB and temporary admin account; all initial dashboard API calls returned HTTP 200. That temporary DB/account was removed.
- Remaining validation: user should test final packaged EXE with their real account and confirm the dashboard on their Windows display. The metrics width change is included but not separately screenshot-verified after that last adjustment.
- Build folders from diagnostic iterations are retained temporarily for the agreed final artifact audit; do not distribute them. The only current candidate for normal testing/distribution is `dist\\JejakKBM\\` as a whole folder.


## Track E8 — Post-success artifact cleanup and test revalidation (2026-11-29)

User confirmed the final desktop EXE launches successfully. Started the final project audit and removed only confirmed generated artifacts:
- Removed 12 old diagnostic package folders: `dist_cleanprobe`, `dist_flatprobe`, `dist_layoutfix` through `dist_layoutfix6`, and `dist_layoutprobe` through `dist_layoutprobe4`. Each was approximately 99.2 MB (~1.19 GB total); all were untracked generated builds, not source or user data.
- Removed PyInstaller intermediate `build/`, generated `JejakKBM.spec`, pytest cache, and Python `__pycache__` folders.
- Preserved the current tested `dist/JejakKBM/` folder and EXE (18,166,109 bytes, 29 Nov 2026 20:21:19 local time), `.venv/`, Git repository, all source files, requirements, and project DB.
- Verified project DB remained 241,664 bytes with original last-write timestamp 29 Nov 2026 12:17:37. No application process was running during cleanup.
- Re-ran full tests after cleanup: 171 passed, 1 existing Starlette/AnyIO deprecation warning. compileall and git diff --check passed (exit code 0).
- Git status after cleanup contains only intended source edits: modified `JEJAKKBM_PROJECT_CONTEXT.md`, `backend/tests/test_frontend_startup.py`, and `frontend/app.py`; no untracked diagnostic build folders remain.

Next audit findings to handle carefully:
- `README.md` still contains some older development/browser-run instructions and endpoint descriptions that should be reconciled with the current native desktop GUI and current app behavior.
- `backend/create_db.py` currently includes `DROP TABLE IF EXISTS teacher_absence_reports`. Do not run this script against user data casually; this statement deletes a legacy table. Decide on a backed-up migration policy before any destructive schema cleanup. Desktop runtime initialization itself does not execute this DROP.
- Next work: source/dependency/documentation audit, then end-to-end role workflow acceptance testing. Do not start APK until EXE workflows and cleanup are accepted.
- No commit/push.



## Track E9 — Source/dependency safety audit (2026-11-29)

- Inspected `desktop_runtime.py`, `frontend/api.py`, `backend/app/database.py`, `backend/create_db.py`, `build_windows.ps1`, requirements, and README.
- Found a destructive legacy cleanup in `backend/create_db.py`: `DROP TABLE IF EXISTS teacher_absence_reports`. Removed it. The setup script now only creates missing tables and adds the two auth columns; it does not drop historical tables.
- Added regression test `backend/tests/test_create_db_script.py`: creates an isolated SQLite database with an unmapped legacy table + sentinel row, runs create_db.py against that temporary DB, and asserts the table/row survives.
- Corrected README documentation: source-dev DB vs packaged EXE DB location; marked old demo seeder as development-only/legacy and not safe for real data; updated teacher review wording; corrected attendance statuses; clarified native desktop GUI and automatic backend; replaced outdated browser GUI launch instructions with separate source-development and EXE instructions.
- Removed duplicate `httpx` declaration from `requirements-dev.txt`; it remains declared in `requirements.txt`.
- Validation: `pip check` reports no broken requirements; full suite 172 passed, 1 existing Starlette/AnyIO deprecation warning; compileall passed; git diff --check passed.
- Project-root database remains 241,664 bytes and retains original last-write timestamp 29 Nov 2026 12:17:37. The new regression test uses only a temporary DB; no user data touched.
- Git changes: modified README, create_db.py, requirements-dev.txt, context doc; existing modified frontend/test files remain; added test_create_db_script.py. No commits/pushes.
- No EXE rebuild was necessary for this track: runtime/UI source included in the existing EXE did not change; only dev database utility, docs, test, and dev requirements changed. Rebuild after future runtime/UI changes.

Next: inspect/execute end-to-end role workflows on an isolated test database, preferably API-backed test clients and native UI smoke checks, before any further pruning. Do not remove legacy models/endpoints until references, compatibility needs, and tests are mapped. APK remains deferred.
