"""Antarmuka JejakKBM menggunakan Python dan Flet."""

import asyncio
from datetime import date
from pathlib import Path

import flet as ft

from frontend.api import ApiClient
from frontend.schedule_excel import export_schedule_xlsx, import_schedule_xlsx


def suggest_next_schedule_values(slots):
    """Suggest the next order, JP number, and time for a class/day schedule."""
    next_order = max((slot["slot_order"] for slot in slots), default=0) + 1
    jp_numbers = [
        slot["jp_number"] for slot in slots
        if slot.get("jp_number") is not None
    ]
    next_jp = max(jp_numbers, default=0) + 1

    if slots:
        last_end = max(slot["end_time"] for slot in slots)
        hour, minute = (int(part) for part in last_end.split(":"))
        start_minutes = hour * 60 + minute
    else:
        start_minutes = 7 * 60

    end_minutes = start_minutes + 45

    def format_time(total_minutes):
        return f"{total_minutes // 60:02d}:{total_minutes % 60:02d}"

    return {
        "slot_order": next_order,
        "jp_number": next_jp,
        "start_time": format_time(start_minutes),
        "end_time": format_time(end_minutes),
    }


def default_schedule_slot_type(day, jp_number):
    """Choose the fixed school activity type for special weekday JP slots."""
    if day == "Monday" and jp_number == 1:
        return "ASSEMBLY"
    if day == "Friday" and jp_number in (1, 2):
        return "COCURRICULAR"
    return "LESSON"


def validate_schedule_week_draft(slots):
    """Return client-side validation messages before submitting a weekly draft."""
    errors = []
    seen_orders = set()
    seen_jp = set()
    by_day = {}
    for slot in slots:
        day = slot["day_of_week"]
        order_key = (day, slot["slot_order"])
        if order_key in seen_orders:
            errors.append(f"{day}: urutan slot {slot['slot_order']} duplikat.")
        seen_orders.add(order_key)

        jp = slot.get("jp_number")
        if slot["slot_type"] == "LESSON" and jp is None:
            errors.append(f"{day}: slot LESSON wajib memiliki nomor JP.")
        if day == "Monday" and jp == 1 and (
            slot["slot_type"] != "ASSEMBLY"
            or slot["start_time"] != "07:00"
            or slot["end_time"] != "07:45"
        ):
            errors.append("Senin JP 1 wajib berupa Apel (07:00-07:45).")
        if day == "Friday" and jp in (1, 2) and slot["slot_type"] != "COCURRICULAR":
            errors.append("Jumat JP 1 dan JP 2 wajib bertipe Kokurikuler.")
        if slot["slot_type"] != "LESSON" and (
            slot.get("teacher_id") or slot.get("subject_id")
        ):
            errors.append(f"{day}: guru/mapel hanya boleh dipasang pada slot LESSON.")
        if jp is not None:
            jp_key = (day, jp)
            if jp_key in seen_jp:
                errors.append(f"{day}: JP {jp} duplikat.")
            seen_jp.add(jp_key)
        try:
            start_parts = slot["start_time"].split(":")
            end_parts = slot["end_time"].split(":")
            if len(start_parts) != 2 or len(end_parts) != 2:
                raise ValueError
            start_hour, start_minute = map(int, start_parts)
            end_hour, end_minute = map(int, end_parts)
            if not (
                0 <= start_hour <= 23 and 0 <= start_minute <= 59
                and 0 <= end_hour <= 23 and 0 <= end_minute <= 59
            ):
                raise ValueError
            start_total = start_hour * 60 + start_minute
            end_total = end_hour * 60 + end_minute
            if end_total <= start_total:
                errors.append(f"{day}: jam selesai harus setelah jam mulai.")
            if jp is not None and end_total - start_total != 45:
                errors.append(f"{day}: slot bernomor JP harus berdurasi 45 menit.")
        except (AttributeError, TypeError, ValueError):
            errors.append(f"{day}: format waktu harus HH:MM yang valid.")
            continue
        by_day.setdefault(day, []).append((start_total, end_total))

    for day, times in by_day.items():
        ordered = sorted(times)
        for previous, current in zip(ordered, ordered[1:]):
            if current[0] < previous[1]:
                errors.append(f"{day}: terdapat waktu slot yang bertabrakan.")
                break
    return errors


def main(page: ft.Page):
    api = ApiClient()
    # Flet 0.86 registers FilePicker as a Service on the root view.
    # Keep one instance for all report exports to avoid duplicate services
    # whenever the role dashboard is rebuilt.
    file_picker = ft.FilePicker()
    page.services.append(file_picker)
    page.title = "JejakKBM"
    page.theme_mode = ft.ThemeMode.LIGHT
    page.theme = ft.Theme(color_scheme_seed=ft.Colors.BLUE_700)
    page.bgcolor = ft.Colors.GREY_50
    page.padding = 20
    page.window_min_width = 360
    page.window_min_height = 600
    # Jangan biarkan root page ikut memanjang; scroll dikelola per panel.
    page.scroll = None

    def notify(message, error=False):
        page.snack_bar = ft.SnackBar(
            content=ft.Text(message),
            bgcolor=ft.Colors.RED_700 if error else ft.Colors.GREEN_700,
        )
        page.snack_bar.open = True
        page.update()

    def responsive_width(desired=320):
        available = page.width - 60 if page.width and page.width > 60 else desired
        return min(desired, available)

    def field(label, value="", password=False, width=320, multiline=False):
        return ft.TextField(
            label=label, value=value, password=password, can_reveal_password=password,
            width=responsive_width(width), multiline=multiline,
        )

    def button(label, action, primary=False):
        return ft.Button(
            label, on_click=action,
            style=ft.ButtonStyle(
                bgcolor=ft.Colors.BLUE_700 if primary else None,
                color=ft.Colors.WHITE if primary else None,
            ),
        )

    def heading(title, subtitle=None):
        items = [ft.Text(title, size=24, weight=ft.FontWeight.BOLD)]
        if subtitle:
            items.append(ft.Text(subtitle, color=ft.Colors.GREY_700))
        return ft.Column(items, spacing=4)

    def panel(title, controls):
        return ft.Container(
            content=ft.Column(
                [
                    ft.Text(title, size=19, weight=ft.FontWeight.BOLD),
                    ft.Divider(color=ft.Colors.GREY_200),
                    *controls,
                ],
                spacing=14,
            ),
            padding=22,
            bgcolor=ft.Colors.WHITE,
            border=ft.Border.all(1, ft.Colors.GREY_200),
            border_radius=16,
            width=None,
        )

    def metric_card(label, value, description=None):
        items = [
            ft.Text(label, size=12, color=ft.Colors.GREY_700),
            ft.Text(str(value), size=28, weight=ft.FontWeight.BOLD),
        ]
        if description:
            items.append(
                ft.Text(description, size=11, color=ft.Colors.GREY_600)
            )
        return ft.Container(
            content=ft.Column(items, spacing=5),
            padding=14,
            width=160,
            bgcolor=ft.Colors.WHITE,
            border=ft.Border.all(1, ft.Colors.GREY_200),
            border_radius=14,
        )

    def show_login(message=None):
        page.clean()
        username = field("Username")
        password = field("Password", password=True)
        full_name = field("Nama lengkap (untuk admin pertama)")
        admin_password = field("Password admin pertama", password=True)

        def login(_):
            try:
                result = api.post("/auth/login", {
                    "username": username.value.strip(),
                    "password": password.value,
                })
                api.token = result["access_token"]
                show_home(result["user"])
            except Exception as error:
                notify(str(error), True)

        def bootstrap(_):
            try:
                api.post("/auth/bootstrap", {
                    "username": username.value.strip(),
                    "full_name": full_name.value.strip(),
                    "password": admin_password.value,
                })
                notify("Admin pertama berhasil dibuat. Silakan login.")
            except Exception as error:
                notify(str(error), True)

        page.add(
            ft.Container(
                content=ft.Container(
                    content=ft.Column(
                        [
                            ft.Text("JejakKBM", size=36, weight=ft.FontWeight.BOLD),
                            ft.Text(
                                "Jurnal Kegiatan Belajar Mengajar Digital",
                                color=ft.Colors.GREY_700,
                            ),
                            ft.Divider(color=ft.Colors.GREY_200),
                            ft.Text("Masuk ke akun", size=18, weight=ft.FontWeight.BOLD),
                            username, password,
                            button("Masuk", login, True),
                            ft.Divider(color=ft.Colors.GREY_200),
                            ft.Text(
                                "Setup awal administrator",
                                weight=ft.FontWeight.BOLD,
                            ),
                            ft.Text(
                                "Gunakan hanya jika belum ada admin yang dibuat.",
                                size=12,
                                color=ft.Colors.GREY_700,
                            ),
                            full_name, admin_password,
                            button("Buat admin pertama", bootstrap),
                            ft.Text(
                                message or "Jika koneksi gagal, periksa konfigurasi backend. Pada aplikasi Windows, lihat launcher.log di %LOCALAPPDATA%\\JejakKBM.",
                                color=ft.Colors.GREY_700,
                                size=12,
                            ),
                        ],
                        width=420,
                        spacing=14,
                    ),
                    padding=30,
                    bgcolor=ft.Colors.WHITE,
                    border=ft.Border.all(1, ft.Colors.GREY_200),
                    border_radius=18,
                ),
                alignment=ft.Alignment.CENTER,
                expand=True,
            )
        )
        page.update()

    def show_home(user):
        page.clean()
        role = user["role"]
        name = user["full_name"]

        def logout(_):
            try:
                api.post("/auth/logout", {})
            except Exception:
                pass
            api.token = None
            show_login("Kamu sudah logout.")

        def load_data(path, params=None, fallback=None):
            try:
                return api.get(path, params)
            except Exception as error:
                notify(str(error), True)
                return [] if fallback is None else fallback

        sections = []

        def section(title, controls):
            sections.append((title, panel(title, controls)))

        header = ft.Row(
            [
                ft.Column(
                    [
                        ft.Text("JejakKBM", size=28, weight=ft.FontWeight.BOLD),
                        ft.Text(
                            f"{name} • {role.replace('_', ' ').title()}",
                            color=ft.Colors.GREY_700,
                        ),
                    ],
                    spacing=2,
                ),
                button("Logout", logout),
            ],
            alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
            vertical_alignment=ft.CrossAxisAlignment.CENTER,
            wrap=True,
        )

        if role == "admin":
            dashboard = load_data(
                "/dashboard/daily",
                {"report_date": str(date.today())},
                fallback={},
            )
            status_counts = dashboard.get("status_counts", {})
            missing_classes = dashboard.get("missing_classes", [])
            submitted_count = sum(
                status_counts.get(status, 0)
                for status in (
                    "SUBMITTED", "RESUBMITTED", "REVISION_REQUIRED",
                    "APPROVED", "REJECTED",
                )
            )
            section("Ringkasan hari ini", [
                ft.Text(
                    f"Pantauan jurnal sekolah • {dashboard.get('report_date', date.today())}",
                    color=ft.Colors.GREY_700,
                ),
                ft.Row(
                    [
                        metric_card("Total kelas", dashboard.get("total_classes", 0)),
                        metric_card("Jurnal tercatat", dashboard.get("total_journals", 0)),
                        metric_card("Sudah dikirim", submitted_count),
                        metric_card("Belum membuat", len(missing_classes)),
                    ],
                    wrap=True,
                    width=max((page.width or 1280) - 400, 320),
                    spacing=12,
                ),
                ft.Text("Status jurnal", weight=ft.FontWeight.BOLD),
                ft.Row(
                    [
                        ft.Chip(label=ft.Text(f"Draft {status_counts.get('DRAFT', 0)}")),
                        ft.Chip(label=ft.Text(f"Menunggu / revisi {status_counts.get('SUBMITTED', 0) + status_counts.get('RESUBMITTED', 0) + status_counts.get('REVISION_REQUIRED', 0)}")),
                        ft.Chip(label=ft.Text(f"Disetujui {status_counts.get('APPROVED', 0)}")),
                        ft.Chip(label=ft.Text(f"Ditolak {status_counts.get('REJECTED', 0)}")),
                    ],
                    wrap=True,
                    spacing=8,
                ),
                ft.Text("Kelas yang belum membuat jurnal", weight=ft.FontWeight.BOLD),
                ft.Text(
                    "\n".join(missing_classes) if missing_classes
                    else "Semua kelas sudah memiliki jurnal untuk tanggal ini."
                ),
            ])

            users = load_data("/users")
            classes = load_data("/classes")
            section("Data pengguna", [
                ft.Text(f"Jumlah akun: {len(users)}"),
                ft.Text("\n".join(
                    f"ID {u['id']} • {u['full_name']} • {u['username']} • {u['role']}"
                    for u in users
                ) or "Belum ada akun."),
            ])
            new_username = field("Username")
            new_name = field("Nama lengkap")
            new_role = ft.Dropdown(
                label="Role", width=responsive_width(320), value="admin",
                options=[
                    ft.DropdownOption(key="admin", text="Admin"),
                ],
            )
            new_user_password = field("Password awal", password=True)

            def create_user(_):
                try:
                    if len(new_user_password.value) < 8:
                        raise RuntimeError("Password awal minimal 8 karakter.")
                    created = api.post("/users", {
                        "username": new_username.value.strip(),
                        "full_name": new_name.value.strip(),
                        "role": new_role.value,
                    })
                    api.put(f"/users/{created['id']}/password", {
                        "password": new_user_password.value,
                    })
                    notify(f"Akun {created['username']} berhasil dibuat.")
                    show_home(user)
                except Exception as error:
                    notify(str(error), True)

            section("Tambah akun admin", [
                new_username, new_name, new_role, new_user_password,
                button("Buat akun admin", create_user, True),
            ])

            teacher_username = field("Username guru")
            teacher_full_name = field("Nama lengkap guru")
            teacher_code = field("Kode guru")
            teacher_password = field("Password awal guru", password=True)

            def create_teacher_account(_):
                try:
                    if len(teacher_password.value) < 8:
                        raise RuntimeError("Password guru minimal 8 karakter.")
                    result = api.post("/teachers/create-with-account", {
                        "username": teacher_username.value.strip(),
                        "full_name": teacher_full_name.value.strip(),
                        "password": teacher_password.value,
                        "teacher_code": teacher_code.value.strip(),
                    })
                    notify(
                        f"Akun guru {result['full_name']} dibuat. "
                        f"Username: {result['username']}."
                    )
                    show_home(user)
                except Exception as error:
                    notify(str(error), True)

            section("Buat akun guru dan kode guru", [
                teacher_username, teacher_full_name, teacher_code, teacher_password,
                button("Buat akun guru", create_teacher_account, True),
                ft.Text("Akun dan kode guru disimpan dalam satu proses."),
            ])

            account_records = list(users)
            account_list = ft.Column(spacing=4)
            account_to_edit = ft.Dropdown(
                label="Pilih akun", width=responsive_width(320), options=[],
            )
            account_edit_name = field("Ubah nama lengkap", width=420)
            account_new_password = field("Password baru (minimal 8 karakter)", password=True)

            def refresh_account_list(_=None):
                account_records.clear()
                account_records.extend(api.get("/users"))
                users[:] = account_records
                account_to_edit.options = [
                    ft.DropdownOption(
                        key=str(item["id"]),
                        text=f"{item['full_name']} • {item['username']} • "
                             f"{item['role']} • "
                             f"{'Aktif' if item['is_active'] else 'Nonaktif'}",
                    )
                    for item in account_records
                ]
                account_to_edit.value = None
                account_list.controls = [
                    ft.Text(
                        f"ID {item['id']} • {item['full_name']} • "
                        f"{item['username']} • {item['role']} • "
                        f"{'Aktif' if item['is_active'] else 'Nonaktif'}"
                    )
                    for item in account_records
                ] or [ft.Text("Belum ada akun.")]

                page.update()

            def load_account_to_edit(_=None):
                selected = next(
                    (item for item in account_records
                     if str(item["id"]) == account_to_edit.value),
                    None,
                )
                if selected is None:
                    return
                account_edit_name.value = selected["full_name"]
                account_new_password.value = ""
                page.update()

            account_to_edit.on_change = load_account_to_edit

            def update_account_name(_):
                try:
                    if not account_to_edit.value:
                        raise RuntimeError("Pilih akun yang akan diubah.")
                    api.put(f"/users/{int(account_to_edit.value)}", {
                        "full_name": account_edit_name.value.strip(),
                    })
                    notify("Nama akun berhasil diperbarui.")
                    refresh_account_list()
                except Exception as error:
                    notify(str(error), True)

            def reset_account_password(_):
                try:
                    if not account_to_edit.value:
                        raise RuntimeError("Pilih akun yang password-nya akan diatur ulang.")
                    if len(account_new_password.value) < 8:
                        raise RuntimeError("Password baru minimal 8 karakter.")
                    api.put(
                        f"/users/{int(account_to_edit.value)}/password",
                        {"password": account_new_password.value},
                    )
                    account_new_password.value = ""
                    notify("Password akun berhasil diatur ulang. Sesi lama akun tersebut tidak berlaku.")
                    page.update()
                except Exception as error:
                    notify(str(error), True)

            def deactivate_account(_):
                try:
                    if not account_to_edit.value:
                        raise RuntimeError("Pilih akun yang akan dinonaktifkan.")
                    selected = next(
                        (item for item in account_records
                         if str(item["id"]) == account_to_edit.value),
                        None,
                    )
                    if selected and selected["id"] == user["id"]:
                        raise RuntimeError("Akun yang sedang digunakan tidak dapat dinonaktifkan.")
                    api.request("DELETE", f"/users/{int(account_to_edit.value)}")
                    notify("Akun dinonaktifkan dan token aktifnya dicabut.")
                    refresh_account_list()
                except Exception as error:
                    notify(str(error), True)

            section("Daftar dan pengelolaan akun", [
                button("Muat ulang daftar akun", refresh_account_list),
                account_list,
                account_to_edit,
                account_edit_name,
                button("Simpan nama", update_account_name, True),
                account_new_password,
                button("Atur ulang password", reset_account_password),
                button("Nonaktifkan akun", deactivate_account),
                ft.Text(
                    "Username dan role tidak dapat diubah dari menu ini. "
                    "Akun admin yang sedang digunakan dan admin aktif terakhir dilindungi.",
                    color=ft.Colors.GREY_700,
                ),
            ])
            refresh_account_list()

            class_name = field("Nama kelas")
            academic_year = field("Tahun ajaran", "2026/2027")
            officer_full_name = field("Nama lengkap petugas kelas")
            officer_password = field("Password awal petugas (minimal 8 karakter)", password=True)
            roster_size = field("Jumlah nomor absen siswa", "40")

            def create_class(_):
                try:
                    if len(officer_password.value) < 8:
                        raise RuntimeError("Password petugas minimal 8 karakter.")
                    if not roster_size.value.isdigit() or not 1 <= int(roster_size.value) <= 60:
                        raise RuntimeError("Jumlah nomor absen harus antara 1 sampai 60.")
                    result = api.post("/classes/create-with-officer", {
                        "name": class_name.value.strip(),
                        "academic_year": academic_year.value.strip(),
                        "officer_full_name": officer_full_name.value.strip(),
                        "officer_password": officer_password.value,
                        "roster_size": int(roster_size.value),
                    })
                    notify(
                        f"Kelas {result['classroom']['name']} dan akun "
                        f"{result['officer']['username']} berhasil dibuat."
                    )
                    show_home(user)
                except Exception as error:
                    notify(str(error), True)

            section("Kelas dan akun petugas kelas", [
                ft.Text("Satu kali simpan akan membuat kelas, akun petugas, dan penugasannya sekaligus."),
                ft.Text(f"Jumlah kelas saat ini: {len(classes)}"),
                class_name, academic_year, officer_full_name, officer_password,
                roster_size,
                button("Buat kelas dan akun petugas", create_class, True),
            ])

            section("Daftar kelas", [
                ft.Text("\n".join(
                    f"{c['name']} • Tahun ajaran {c['academic_year']}"
                    for c in classes
                ) or "Belum ada kelas."),
            ])
            subject_name = field("Nama mata pelajaran")
            subject_edit_choice = ft.Dropdown(
                label="Pilih mata pelajaran untuk diubah", width=responsive_width(320), options=[],
            )
            subject_edit_name = field("Nama baru", width=420)
            subject_records = []
            subject_list = ft.Column(spacing=4)

            def refresh_subjects(_=None):
                try:
                    subject_records.clear()
                    subject_records.extend(api.get("/subjects"))
                    subject_edit_choice.options = [
                        ft.DropdownOption(key=str(item['id']), text=f"{item['name']} (ID {item['id']})")
                        for item in subject_records
                    ]
                    subject_edit_choice.value = None
                    subject_list.controls = [
                        ft.Text(f"ID {item['id']} • {item['name']}")
                        for item in subject_records
                    ] or [ft.Text("Belum ada mata pelajaran.")]
                    page.update()
                except Exception as error:
                    notify(str(error), True)

            def load_subject_to_edit(_=None):
                selected = next(
                    (item for item in subject_records if str(item['id']) == subject_edit_choice.value),
                    None,
                )
                if selected:
                    subject_edit_name.value = selected['name']
                    page.update()

            subject_edit_choice.on_change = load_subject_to_edit

            def create_subject(_):
                try:
                    result = api.post("/subjects", {"name": subject_name.value.strip()})
                    notify(f"Mata pelajaran dibuat. ID: {result['id']}")
                    show_home(user)
                except Exception as error:
                    notify(str(error), True)

            def update_subject_name(_):
                try:
                    if not subject_edit_choice.value:
                        raise RuntimeError("Pilih mata pelajaran yang akan diubah.")
                    result = api.put(
                        f"/subjects/{int(subject_edit_choice.value)}",
                        {"name": subject_edit_name.value.strip()},
                    )
                    notify(f"Nama mata pelajaran diperbarui menjadi {result['name']}.")
                    show_home(user)
                except Exception as error:
                    notify(str(error), True)

            section("Pengelolaan mata pelajaran", [
                subject_name, button("Tambah mata pelajaran", create_subject, True),
                ft.Divider(),
                button("Muat ulang daftar mata pelajaran", refresh_subjects),
                subject_list, subject_edit_choice, subject_edit_name,
                button("Simpan perubahan nama", update_subject_name),
                ft.Text("Mata pelajaran tidak dihapus agar riwayat jadwal dan jurnal tetap konsisten.", color=ft.Colors.GREY_700),
            ])
            refresh_subjects()

            matrix_class = ft.Dropdown(
                label="Kelas rekap", width=responsive_width(320),
                options=[
                    ft.DropdownOption(key=str(c["id"]), text=c["name"])
                    for c in classes
                ],
            )
            matrix_start = field("Tanggal mulai (YYYY-MM-DD)", str(date.today().replace(day=1)))
            matrix_end = field("Tanggal akhir (YYYY-MM-DD)", str(date.today()))
            matrix_result = ft.Column(scroll=ft.ScrollMode.AUTO, spacing=4)
            # Reuse the service registered once in main().
            matrix_export_picker = file_picker

            def matrix_report_params():
                if not matrix_class.value:
                    raise RuntimeError("Pilih kelas terlebih dahulu.")
                return {
                    "class_id": int(matrix_class.value),
                    "start_date": matrix_start.value.strip(),
                    "end_date": matrix_end.value.strip(),
                }

            def load_attendance_matrix(_=None):
                try:
                    result = api.get(
                        "/reports/class-attendance-matrix", matrix_report_params()
                    )
                    matrix_result.controls.clear()
                    matrix_result.controls.append(
                        ft.Text(
                            f"Rekap {result['class_name']} • "
                            f"{result['start_date']} s.d. {result['end_date']}",
                            weight=ft.FontWeight.BOLD,
                        )
                    )
                    matrix_result.controls.append(
                        ft.Text("Kode: H Hadir • S Sakit • I Izin • D Dispensasi • A Alpa • - Belum ada catatan")
                    )
                    headers = [ft.DataColumn(ft.Text("No."))] + [
                        ft.DataColumn(ft.Text(day[5:]))
                        for day in result["dates"]
                    ]
                    rows = []
                    for item in result["attendance_numbers"]:
                        cells = [ft.DataCell(ft.Text(str(item["attendance_number"])))]
                        cells.extend(
                            ft.DataCell(ft.Text(item["days"][day]))
                            for day in result["dates"]
                        )
                        rows.append(ft.DataRow(cells=cells))
                    matrix_result.controls.append(
                        ft.Row(
                            [ft.DataTable(columns=headers, rows=rows, column_spacing=12)],
                            scroll=ft.ScrollMode.AUTO,
                        )
                    )
                    page.update()
                except Exception as error:
                    notify(str(error), True)

            async def download_attendance_matrix(extension):
                try:
                    content = await asyncio.to_thread(
                        api.download,
                        f"/reports/class-attendance-matrix.{extension}",
                        matrix_report_params(),
                    )
                    filename = (
                        f"rekap_absensi_{matrix_class.value}_"
                        f"{matrix_start.value.strip()}_{matrix_end.value.strip()}.{extension}"
                    )
                    saved_path = await matrix_export_picker.save_file(
                        dialog_title="Simpan rekap absensi",
                        file_name=filename,
                        allowed_extensions=[extension],
                        src_bytes=content,
                    )
                    if saved_path:
                        notify(f"File berhasil disimpan: {saved_path}")
                except Exception as error:
                    notify(str(error), True)

            async def export_matrix_xlsx(_):
                await download_attendance_matrix("xlsx")

            async def export_matrix_pdf(_):
                await download_attendance_matrix("pdf")

            section("Rekap absensi per nomor absen", [
                matrix_class, ft.Row([matrix_start, matrix_end], wrap=True),
                ft.Row([
                    button("Tampilkan rekap", load_attendance_matrix, True),
                    button("Ekspor Excel", export_matrix_xlsx),
                    button("Ekspor PDF", export_matrix_pdf),
                ], wrap=True),
                matrix_result,
            ])

            report_class = ft.Dropdown(
                label="Filter kelas (kosong = semua kelas)",
                width=responsive_width(320),
                options=[
                    ft.DropdownOption(key=str(c["id"]), text=c["name"])
                    for c in classes
                ],
            )
            report_start = field(
                "Tanggal mulai (YYYY-MM-DD)",
                str(date.today().replace(day=1)),
            )
            report_end = field("Tanggal akhir (YYYY-MM-DD)", str(date.today()))
            report_result = ft.Column(spacing=4)
            # Reuse the service registered once in main().
            export_picker = file_picker

            def report_params():
                params = {
                    "start_date": report_start.value.strip(),
                    "end_date": report_end.value.strip(),
                }
                if report_class.value:
                    params["class_id"] = int(report_class.value)
                return params

            def load_kbm_report(_=None):
                try:
                    result = api.get("/reports/kbm-implementation", report_params())
                    report_result.controls.clear()
                    report_result.controls.extend([
                        ft.Text(
                            f"Periode {result['start_date']} s.d. {result['end_date']}",
                            weight=ft.FontWeight.BOLD,
                        ),
                        ft.Text(
                            f"Kelas: {result['class_count']} • "
                            f"JP terjadwal: {result['scheduled_jp']} • "
                            f"JP tercatat: {result['recorded_jp']} • "
                            f"Jurnal: {result['journals']} • Sesi: {result['sessions']}"
                        ),
                    ])
                    columns = [
                        ft.DataColumn(ft.Text("Kelas")),
                        ft.DataColumn(ft.Text("JP Jadwal")),
                        ft.DataColumn(ft.Text("JP Catat")),
                        ft.DataColumn(ft.Text("Pelaksanaan")),
                        ft.DataColumn(ft.Text("Jurnal")),
                        ft.DataColumn(ft.Text("Sesi")),
                        ft.DataColumn(ft.Text("Disetujui")),
                    ]
                    rows = [
                        ft.DataRow(cells=[
                            ft.DataCell(ft.Text(item["class_name"])),
                            ft.DataCell(ft.Text(str(item["scheduled_jp"]))),
                            ft.DataCell(ft.Text(str(item["recorded_jp"]))),
                            ft.DataCell(ft.Text(
                                f"{item['implementation_rate']}%"
                                if item["implementation_rate"] is not None else "-"
                            )),
                            ft.DataCell(ft.Text(str(item["journals"]))),
                            ft.DataCell(ft.Text(str(item["sessions"]))),
                            ft.DataCell(ft.Text(str(item["approved"]))),
                        ])
                        for item in result["classes"]
                    ]
                    report_result.controls.append(
                        ft.Row(
                            [ft.DataTable(columns=columns, rows=rows, column_spacing=14)],
                            scroll=ft.ScrollMode.AUTO,
                        )
                    )
                    report_result.controls.append(
                        ft.Text(result["schedule_note"], size=12, color=ft.Colors.GREY_700)
                    )
                    page.update()
                except Exception as error:
                    notify(str(error), True)

            async def download_kbm_report(extension):
                try:
                    content = await asyncio.to_thread(
                        api.download,
                        f"/reports/kbm-implementation.{extension}",
                        report_params(),
                    )
                    filename = (
                        f"rekap_kbm_{report_start.value.strip()}_"
                        f"{report_end.value.strip()}.{extension}"
                    )
                    saved_path = await export_picker.save_file(
                        dialog_title="Simpan rekap KBM",
                        file_name=filename,
                        allowed_extensions=[extension],
                        src_bytes=content,
                    )
                    if saved_path:
                        notify(f"File berhasil disimpan: {saved_path}")
                except Exception as error:
                    notify(str(error), True)

            async def export_xlsx(_):
                await download_kbm_report("xlsx")

            async def export_pdf(_):
                await download_kbm_report("pdf")

            async def export_csv(_):
                await download_kbm_report("csv")

            section("Rekap pelaksanaan KBM", [
                report_class, ft.Row([report_start, report_end], wrap=True),
                ft.Row([
                    button("Tampilkan rekap", load_kbm_report, True),
                    button("Ekspor Excel", export_xlsx),
                    button("Ekspor PDF", export_pdf),
                    button("Ekspor CSV", export_csv),
                ], wrap=True),
                report_result,
            ])

            # Jalur pembuatan/assignment slot satu-per-satu digantikan editor mingguan.
            # Endpoint lama tetap ada untuk kompatibilitas, tetapi tidak ditampilkan di UI.
            subjects = load_data("/subjects")
            teachers = [u for u in users if u["role"] == "teacher"]

            # Editor mingguan menyimpan perubahan di memori sampai tombol Simpan ditekan.
            week_days = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday"]
            week_day_names = {
                "Monday": "Senin", "Tuesday": "Selasa", "Wednesday": "Rabu",
                "Thursday": "Kamis", "Friday": "Jumat", "Saturday": "Sabtu",
            }
            week_class = ft.Dropdown(
                label="Kelas", width=responsive_width(320),
                value=str(classes[0]["id"]) if classes else None,
                options=[
                    ft.DropdownOption(key=str(item["id"]), text=item["name"])
                    for item in classes
                ],
            )
            week_grid = ft.Row(
                spacing=10,
                scroll=ft.ScrollMode.AUTO,
                vertical_alignment=ft.CrossAxisAlignment.START,
            )
            week_status = ft.Text("Pilih kelas untuk memuat jadwal mingguan.")
            week_draft = []
            selected_week_key = {"value": None}
            week_dirty = {"value": False}
            loaded_week_class = {"value": week_class.value}
            new_week_key = {"value": 0}
            copied_week_slot = {"value": None}

            editor_day = ft.Dropdown(
                label="Hari", width=responsive_width(220), value="Monday",
                options=[
                    ft.DropdownOption(key=day, text=week_day_names[day])
                    for day in week_days
                ],
            )
            copy_target_day = ft.Dropdown(
                label="Hari tujuan duplikasi", width=responsive_width(220),
                options=[
                    ft.DropdownOption(key=day, text=week_day_names[day])
                    for day in week_days
                ],
            )
            editor_order = field("Urutan slot", "1", width=130)
            editor_jp = field("Nomor JP", "1", width=130)
            editor_start = field("Mulai", "07:00", width=130)
            editor_end = field("Selesai", "07:45", width=130)
            editor_type = ft.Dropdown(
                label="Jenis kegiatan", width=responsive_width(260), value="LESSON",
                options=[
                    ft.DropdownOption(key="LESSON", text="Pelajaran"),
                    ft.DropdownOption(key="ASSEMBLY", text="Apel"),
                    ft.DropdownOption(key="COCURRICULAR", text="Kokurikuler"),
                    ft.DropdownOption(key="BREAK", text="Istirahat"),
                    ft.DropdownOption(key="FREE", text="Jam kosong"),
                    ft.DropdownOption(key="SPECIAL_EVENT", text="Acara khusus"),
                ],
            )
            editor_subject = ft.Dropdown(
                label="Mata pelajaran (opsional)", width=responsive_width(300),
                options=[ft.DropdownOption(key="", text="— Belum ditetapkan —")] + [
                    ft.DropdownOption(key=str(item["id"]), text=item["name"])
                    for item in subjects
                ],
            )
            editor_teacher = ft.Dropdown(
                label="Guru pengajar (opsional)", width=responsive_width(300),
                options=[ft.DropdownOption(key="", text="— Belum ditetapkan —")] + [
                    ft.DropdownOption(key=str(item["id"]), text=item["full_name"])
                    for item in teachers
                ],
            )
            editor_fields = ft.Column([
                editor_day,
                ft.Row([editor_order, editor_jp, editor_start, editor_end], wrap=True),
                editor_type,
                editor_subject,
                editor_teacher,
            ], spacing=10)

            def week_key(slot):
                return slot.get("_draft_key") or f"slot-{slot['id']}"

            def render_week_grid():
                week_grid.controls.clear()
                for day in week_days:
                    day_slots = sorted(
                        [slot for slot in week_draft if slot["day_of_week"] == day],
                        key=lambda slot: (slot["slot_order"], slot["start_time"]),
                    )
                    cards = []
                    for slot in day_slots:
                        description = (
                            f"JP {slot['jp_number']}" if slot.get("jp_number")
                            else slot["slot_type"].replace("_", " ").title()
                        )
                        details = " • ".join(
                            value for value in (
                                slot.get("subject_name"),
                                slot.get("teacher_name"),
                            ) if value
                        )
                        label = (
                            f"{description}\n{slot['start_time']}–{slot['end_time']}"
                            + (f"\n{details}" if details else "")
                        )
                        is_selected = week_key(slot) == selected_week_key["value"]
                        cards.append(ft.Button(
                            label,
                            width=190,
                            on_click=lambda _, key=week_key(slot): select_week_slot(key),
                            style=ft.ButtonStyle(
                                bgcolor=ft.Colors.BLUE_100 if is_selected else ft.Colors.GREY_100,
                                color=ft.Colors.BLUE_900 if is_selected else ft.Colors.GREY_900,
                            ),
                        ))
                    if not cards:
                        cards = [ft.Text("Belum ada slot", size=12, color=ft.Colors.GREY_500)]
                    week_grid.controls.append(ft.Container(
                        content=ft.Column(
                            [ft.Text(week_day_names[day], weight=ft.FontWeight.BOLD), *cards],
                            spacing=8,
                        ),
                        width=210,
                        padding=12,
                        bgcolor=ft.Colors.WHITE,
                        border=ft.Border.all(1, ft.Colors.GREY_200),
                        border_radius=12,
                    ))
                if not week_draft:
                    week_status.value = "Belum ada slot dalam jadwal kelas ini."
                elif week_dirty["value"]:
                    week_status.value = (
                        f"{len(week_draft)} slot dalam draft. Perubahan belum tersimpan."
                    )
                else:
                    week_status.value = f"{len(week_draft)} slot tersimpan di database."
                page.update()

            def select_week_slot(key):
                selected_week_key["value"] = key
                selected = next(
                    (slot for slot in week_draft if week_key(slot) == key), None
                )
                if selected is None:
                    return
                editor_day.value = selected["day_of_week"]
                editor_order.value = str(selected["slot_order"])
                editor_jp.value = str(selected.get("jp_number") or "")
                editor_start.value = selected["start_time"]
                editor_end.value = selected["end_time"]
                editor_type.value = selected["slot_type"]
                editor_subject.value = (
                    str(selected["subject_id"]) if selected.get("subject_id") else ""
                )
                editor_teacher.value = (
                    str(selected["teacher_id"]) if selected.get("teacher_id") else ""
                )
                update_week_editor_type()
                render_week_grid()

            def update_week_editor_type(_=None):
                is_lesson = editor_type.value == "LESSON"
                editor_subject.disabled = not is_lesson
                editor_teacher.disabled = not is_lesson
                if not is_lesson:
                    editor_subject.value = ""
                    editor_teacher.value = ""
                page.update()

            editor_type.on_change = update_week_editor_type

            def load_week_schedule(_=None):
                requested_class = week_class.value
                if week_dirty["value"]:
                    if requested_class != loaded_week_class["value"]:
                        week_class.value = loaded_week_class["value"]
                        page.update()
                        notify(
                            "Kelas tidak diganti karena masih ada draft belum tersimpan. "
                            "Simpan atau buang draft terlebih dahulu.",
                            True,
                        )
                    else:
                        notify(
                            "Draft belum tersimpan. Simpan atau gunakan "
                            "'Buang draft & muat ulang' untuk membuang perubahan.",
                            True,
                        )
                    return
                if not week_class.value:
                    week_draft.clear()
                    loaded_week_class["value"] = None
                    render_week_grid()
                    return
                try:
                    result = api.get(f"/classes/{int(week_class.value)}/schedule-week")
                    week_draft.clear()
                    for slot in result:
                        item = dict(slot)
                        item["_draft_key"] = f"slot-{slot['id']}"
                        week_draft.append(item)
                    selected_week_key["value"] = None
                    loaded_week_class["value"] = str(week_class.value)
                    week_dirty["value"] = False
                    render_week_grid()
                except Exception as error:
                    notify(str(error), True)

            def discard_week_draft_and_reload(_):
                week_dirty["value"] = False
                load_week_schedule()

            def add_week_slot(_):
                if not week_class.value:
                    notify("Pilih kelas terlebih dahulu.", True)
                    return
                day = editor_day.value
                same_day = [slot for slot in week_draft if slot["day_of_week"] == day]
                suggestion = suggest_next_schedule_values(same_day)
                new_week_key["value"] += 1
                item = {
                    "id": None,
                    "_draft_key": f"new-{new_week_key['value']}",
                    "day_of_week": day,
                    "slot_order": suggestion["slot_order"],
                    "jp_number": suggestion["jp_number"],
                    "start_time": suggestion["start_time"],
                    "end_time": suggestion["end_time"],
                    "slot_type": default_schedule_slot_type(
                        day, suggestion["jp_number"]
                    ),
                    "teacher_id": None,
                    "teacher_name": None,
                    "subject_id": None,
                    "subject_name": None,
                }
                week_draft.append(item)
                week_dirty["value"] = True
                select_week_slot(week_key(item))

            def apply_week_slot(_):
                key = selected_week_key["value"]
                selected = next(
                    (slot for slot in week_draft if week_key(slot) == key), None
                )
                if selected is None:
                    notify("Pilih slot pada grid atau buat slot baru.", True)
                    return
                original = dict(selected)
                try:
                    selected.update({
                        "day_of_week": editor_day.value,
                        "slot_order": int(editor_order.value),
                        "jp_number": int(editor_jp.value) if editor_jp.value.strip() else None,
                        "start_time": editor_start.value.strip(),
                        "end_time": editor_end.value.strip(),
                        "slot_type": editor_type.value,
                        "subject_id": int(editor_subject.value) if editor_subject.value else None,
                        "teacher_id": int(editor_teacher.value) if editor_teacher.value else None,
                    })
                    if selected["slot_type"] != "LESSON":
                        selected["subject_id"] = None
                        selected["teacher_id"] = None
                    selected["subject_name"] = next(
                        (item["name"] for item in subjects
                         if item["id"] == selected["subject_id"]), None
                    )
                    selected["teacher_name"] = next(
                        (item["full_name"] for item in teachers
                         if item["id"] == selected["teacher_id"]), None
                    )
                    errors = validate_schedule_week_draft([
                        item for item in week_draft
                        if item is not selected
                    ] + [selected])
                    if errors:
                        selected.clear()
                        selected.update(original)
                        notify(errors[0], True)
                        return
                    week_dirty["value"] = True
                    render_week_grid()
                    notify("Perubahan slot masuk ke draft. Tekan Simpan seluruh jadwal untuk menyimpan.")
                except (TypeError, ValueError) as error:
                    notify(f"Periksa nomor JP, urutan, dan waktu: {error}", True)

            def remove_week_slot(_):
                key = selected_week_key["value"]
                selected = next(
                    (slot for slot in week_draft if week_key(slot) == key), None
                )
                if selected is None:
                    notify("Pilih slot yang akan dihapus.", True)
                    return
                week_draft.remove(selected)
                selected_week_key["value"] = None
                week_dirty["value"] = True
                render_week_grid()

            def copy_week_slot(_):
                key = selected_week_key["value"]
                selected = next(
                    (slot for slot in week_draft if week_key(slot) == key), None
                )
                if selected is None:
                    notify("Pilih slot yang akan disalin.", True)
                    return
                copied_week_slot["value"] = dict(selected)
                notify("Slot disalin. Pilih hari tujuan lalu tekan Tempel slot.")

            def paste_week_slot(_):
                source = copied_week_slot["value"]
                if source is None:
                    notify("Belum ada slot yang disalin.", True)
                    return
                target_day = editor_day.value
                same_day = [slot for slot in week_draft if slot["day_of_week"] == target_day]
                suggestion = suggest_next_schedule_values(same_day)
                new_week_key["value"] += 1
                copied = dict(source)
                copied.update({
                    "id": None,
                    "_draft_key": f"new-{new_week_key['value']}",
                    "day_of_week": target_day,
                    "slot_order": suggestion["slot_order"],
                })
                week_draft.append(copied)
                errors = validate_schedule_week_draft(week_draft)
                if errors:
                    week_draft.remove(copied)
                    notify("Slot tidak dapat ditempel: " + errors[0], True)
                    return
                week_dirty["value"] = True
                select_week_slot(week_key(copied))
                notify(f"Slot berhasil ditempel ke {week_day_names[target_day]} dalam draft.")

            def duplicate_week_day(_):
                source_day = editor_day.value
                target_day = copy_target_day.value
                if not target_day:
                    notify("Pilih hari tujuan duplikasi.", True)
                    return
                if source_day == target_day:
                    notify("Hari sumber dan tujuan harus berbeda.", True)
                    return
                source_slots = [
                    slot for slot in week_draft if slot["day_of_week"] == source_day
                ]
                if not source_slots:
                    notify("Hari sumber belum memiliki slot.", True)
                    return
                if any(slot["day_of_week"] == target_day for slot in week_draft):
                    notify(
                        "Hari tujuan sudah memiliki slot. Kosongkan dulu agar tidak tertimpa.",
                        True,
                    )
                    return
                clones = []
                for source in source_slots:
                    new_week_key["value"] += 1
                    clone = dict(source)
                    clone.update({
                        "id": None,
                        "_draft_key": f"new-{new_week_key['value']}",
                        "day_of_week": target_day,
                    })
                    clones.append(clone)
                week_draft.extend(clones)
                errors = validate_schedule_week_draft(week_draft)
                if errors:
                    for clone in clones:
                        week_draft.remove(clone)
                    notify("Hari tidak dapat diduplikasi: " + errors[0], True)
                    return
                week_dirty["value"] = True
                render_week_grid()
                notify(
                    f"{len(clones)} slot berhasil diduplikasi ke "
                    f"{week_day_names[target_day]} dalam draft."
                )

            async def import_week_excel(_):
                if not week_class.value:
                    notify("Pilih kelas sebelum mengimpor Excel.", True)
                    return
                if week_dirty["value"]:
                    notify(
                        "Draft belum tersimpan. Simpan atau buang draft sebelum impor Excel.",
                        True,
                    )
                    return
                try:
                    selected_files = await file_picker.pick_files(
                        dialog_title="Pilih template jadwal JejakKBM",
                        allowed_extensions=["xlsx"],
                        allow_multiple=False,
                        with_data=True,
                    )
                    if not selected_files:
                        return
                    selected_file = selected_files[0]
                    content = selected_file.bytes
                    if not content and selected_file.path:
                        content = Path(selected_file.path).read_bytes()
                    if not content:
                        raise RuntimeError("Isi file Excel tidak dapat dibaca.")
                    imported_slots = import_schedule_xlsx(
                        content,
                        int(week_class.value),
                        subjects,
                        teachers,
                    )
                    errors = validate_schedule_week_draft(imported_slots)
                    if errors:
                        raise RuntimeError("Jadwal Excel tidak valid: " + errors[0])
                    week_draft.clear()
                    week_draft.extend(imported_slots)
                    selected_week_key["value"] = None
                    week_dirty["value"] = True
                    render_week_grid()
                    notify(
                        f"{len(imported_slots)} slot berhasil dimuat ke draft. "
                        "Database belum berubah sampai tombol Simpan ditekan."
                    )
                except Exception as error:
                    notify(str(error), True)

            async def export_week_excel(_):
                if not week_class.value:
                    notify("Pilih kelas sebelum mengekspor Excel.", True)
                    return
                try:
                    class_record = next(
                        item for item in classes
                        if item["id"] == int(week_class.value)
                    )
                    content = export_schedule_xlsx(
                        class_record["id"],
                        class_record["name"],
                        week_draft,
                        subjects,
                        teachers,
                    )
                    saved_path = await file_picker.save_file(
                        dialog_title="Ekspor jadwal mingguan",
                        file_name=f"jadwal_{class_record['name'].replace(' ', '_')}.xlsx",
                        allowed_extensions=["xlsx"],
                        src_bytes=content,
                    )
                    if saved_path:
                        notify(f"File jadwal berhasil disimpan: {saved_path}")
                except Exception as error:
                    notify(str(error), True)

            def save_week_schedule(_):
                if not week_class.value:
                    notify("Pilih kelas terlebih dahulu.", True)
                    return
                errors = validate_schedule_week_draft(week_draft)
                if errors:
                    notify("Jadwal belum valid: " + errors[0], True)
                    return
                payload = {
                    "slots": [
                        {
                            key: value for key, value in slot.items()
                            if key in {
                                "id", "day_of_week", "slot_order", "jp_number",
                                "start_time", "end_time", "slot_type",
                                "teacher_id", "subject_id",
                            }
                        }
                        for slot in week_draft
                    ]
                }
                save_week_button.disabled = True
                page.update()
                try:
                    result = api.put(
                        f"/classes/{int(week_class.value)}/schedule-week",
                        payload,
                    )
                    notify(
                        f"Jadwal tersimpan: {result['saved_slots']} slot, "
                        f"{result['deleted_slots']} slot dihapus."
                    )
                    week_dirty["value"] = False
                    load_week_schedule()
                except Exception as error:
                    notify(str(error), True)
                finally:
                    save_week_button.disabled = False
                    page.update()

            week_class.on_change = load_week_schedule
            if week_class.value:
                load_week_schedule()
            save_week_button = button("Simpan seluruh jadwal", save_week_schedule, True)
            section("Editor jadwal mingguan", [
                ft.Text(
                    "Pilih kelas, lalu pilih slot pada kolom hari untuk mengubahnya. "
                    "Perubahan disimpan sebagai draft sampai seluruh jadwal divalidasi "
                    "dan tombol Simpan seluruh jadwal ditekan."
                ),
                week_class,
                week_grid,
                ft.Divider(color=ft.Colors.GREY_200),
                ft.Text("Editor slot terpilih", weight=ft.FontWeight.BOLD),
                editor_fields,
                ft.Row([
                    button("Slot baru", add_week_slot),
                    button("Terapkan ke draft", apply_week_slot),
                    button("Hapus dari draft", remove_week_slot),
                    button("Salin slot", copy_week_slot),
                    button("Tempel slot", paste_week_slot),
                ], wrap=True),
                ft.Row([
                    copy_target_day,
                    button("Duplikasi hari", duplicate_week_day),
                    button("Muat ulang", load_week_schedule),
                    button("Buang draft & muat ulang", discard_week_draft_and_reload),
                    save_week_button,
                ], wrap=True),
                ft.Row([
                    button("Impor Excel ke draft", import_week_excel),
                    button("Ekspor draft ke Excel", export_week_excel),
                ], wrap=True),
                week_status,
            ])

            teachers = [u for u in users if u["role"] == "teacher"]
            duty_date = field("Tanggal piket", str(date.today()))
            teacher_id = ft.Dropdown(
                label="Guru piket", width=responsive_width(320),
                options=[ft.DropdownOption(key=str(t["id"]), text=f"{t['full_name']} (ID {t['id']})") for t in teachers],
            )

            duty_roster_list = ft.Column(spacing=4)

            def refresh_duty_rosters(_=None):
                try:
                    if not duty_date.value.strip():
                        raise RuntimeError("Tanggal piket wajib diisi.")
                    rosters = api.get(
                        "/duty-rosters", {"duty_date": duty_date.value.strip()}
                    )
                    duty_roster_list.controls = [
                        ft.Text(
                            f"{item['duty_date']} • {item['teacher_name']} "
                            f"({item['username']})"
                        )
                        for item in rosters
                    ] or [ft.Text("Belum ada guru piket pada tanggal ini.")]
                    page.update()
                except Exception as error:
                    duty_roster_list.controls = [
                        ft.Text(f"Gagal memuat jadwal piket: {error}")
                    ]
                    notify(str(error), True)
                    page.update()

            def assign_duty(_):
                try:
                    if not duty_date.value.strip():
                        raise RuntimeError("Tanggal piket wajib diisi.")
                    if not teacher_id.value:
                        raise RuntimeError("Pilih guru yang akan ditugaskan.")
                    api.post("/duty-rosters", {
                        "duty_date": duty_date.value.strip(),
                        "teacher_user_id": int(teacher_id.value),
                        "assigned_by_user_id": user["id"],
                    })
                    notify("Jadwal guru piket berhasil disimpan.")
                    refresh_duty_rosters()
                except Exception as error:
                    notify(str(error), True)

            duty_date.on_change = refresh_duty_rosters
            section("Penugasan guru piket", [
                duty_date, teacher_id,
                button("Simpan jadwal piket", assign_duty),
                button("Muat ulang jadwal piket", refresh_duty_rosters),
                duty_roster_list,
            ])
            refresh_duty_rosters()

        elif role == "class_officer":
            classes = load_data("/classes")
            all_journals = load_data("/journals")
            journals = [
                item for item in all_journals
                if item["officer_user_id"] == user["id"]
            ]
            section("Ringkasan tugas", [
                ft.Row(
                    [
                        metric_card("Total jurnal", len(journals)),
                        metric_card(
                            "Draft",
                            sum(item["status"] == "DRAFT" for item in journals),
                        ),
                        metric_card(
                            "Sudah dikirim",
                            sum(item["status"] != "DRAFT" for item in journals),
                        ),
                    ],
                    wrap=True,
                    spacing=12,
                ),
                ft.Text(
                    "Pantau jurnal yang sudah dibuat dan kirim jurnal berstatus Draft setelah seluruh data lengkap.",
                    color=ft.Colors.GREY_700,
                ),
            ])
            journal_date = field("Tanggal jurnal", str(date.today()))
            class_choice = ft.Dropdown(
                label="Kelas yang ditugaskan", width=responsive_width(320), options=[],
            )

            def refresh_officer_classes(_=None):
                class_choice.options = []
                class_choice.value = None
                try:
                    selected_date = journal_date.value.strip()
                    assigned_classes = []
                    for classroom in classes:
                        try:
                            assignment = api.get(
                                f"/classes/{classroom['id']}/officer-current",
                                {"on_date": selected_date},
                            )
                        except RuntimeError as error:
                            if str(error).startswith("404:"):
                                continue
                            raise
                        if assignment["user_id"] == user["id"]:
                            assigned_classes.append(classroom)
                    class_choice.options = [
                        ft.DropdownOption(
                            key=str(item["id"]), text=item["name"]
                        )
                        for item in assigned_classes
                    ]
                    if not assigned_classes:
                        notify("Tidak ada kelas yang ditugaskan ke akun ini pada tanggal tersebut.", True)
                except Exception as error:
                    notify(str(error), True)
                page.update()

            journal_date.on_change = refresh_officer_classes
            refresh_officer_classes()

            def create_journal(_):
                try:
                    if not class_choice.value:
                        raise RuntimeError("Pilih kelas yang ditugaskan terlebih dahulu.")
                    if not journal_date.value.strip():
                        raise RuntimeError("Tanggal jurnal wajib diisi.")
                    result = api.post("/journals", {
                        "class_id": int(class_choice.value),
                        "journal_date": journal_date.value.strip(),
                        "officer_user_id": user["id"],
                    })
                    notify(f"Jurnal tanggal {result['journal_date']} siap. ID: {result['id']}")
                    show_home(user)
                except Exception as error:
                    notify(str(error), True)

            section("Buat jurnal harian", [
                class_choice, journal_date,
                button("Buat / buka jurnal", create_journal, True),
            ])

            journal_rows = []
            for journal in journals:
                class_label = next(
                    (c["name"] for c in classes if c["id"] == journal["class_id"]),
                    f"Kelas {journal['class_id']}",
                )
                journal_card_controls = [
                    ft.Row(
                        [
                            ft.Text(
                                f"{class_label} • {journal['journal_date']}",
                                weight=ft.FontWeight.BOLD,
                            ),
                            ft.Chip(label=ft.Text(journal["status"])),
                        ],
                        wrap=True,
                    ),
                    ft.Text(
                        f"Nomor jurnal: #{journal['id']}",
                        size=12,
                        color=ft.Colors.GREY_600,
                    ),
                ]
                journal_detail = ft.Column(spacing=4)

                def show_officer_journal_detail(
                    _, class_id=journal["class_id"],
                    journal_date=journal["journal_date"],
                    target=journal_detail,
                ):
                    try:
                        detail = api.get(
                            f"/dashboard/classes/{class_id}",
                            {"report_date": journal_date},
                        )
                        lines = [
                            f"Status: {detail['journal_status']}",
                            f"Jumlah sesi: {detail['total_sessions']}",
                            "Rekap kehadiran: " + ", ".join(
                                f"{key}: {value}"
                                for key, value in detail["attendance_counts"].items()
                            ),
                        ]
                        for session in detail["sessions"]:
                            lines.extend([
                                f"JP {', '.join(map(str, session['jp_numbers']))} • "
                                f"{session['subject_name']} • {session['teacher_name']}",
                                f"Materi: {session['material']}",
                                f"Waktu aktual: {session['actual_start_time']}-"
                                f"{session['actual_end_time']}",
                            ])
                        target.controls = [ft.Text(line) for line in lines]
                        page.update()
                    except Exception as error:
                        notify(str(error), True)

                journal_card_controls.extend([
                    button("Lihat ringkasan jurnal", show_officer_journal_detail),
                    journal_detail,
                ])
                if journal["officer_user_id"] == user["id"] and journal["status"] == "DRAFT":
                    def submit_journal(_, journal_id=journal["id"]):
                        try:
                            api.post(f"/journals/{journal_id}/submit", {
                                "officer_user_id": user["id"],
                            })
                            notify(f"Jurnal #{journal_id} berhasil dikirim.")
                            show_home(user)
                        except Exception as error:
                            notify(str(error), True)
                    journal_card_controls.append(
                        button(f"Kirim jurnal #{journal['id']}", submit_journal, True)
                    )
                journal_rows.append(
                    ft.Container(
                        content=ft.Column(journal_card_controls, spacing=10),
                        padding=16,
                        bgcolor=ft.Colors.GREY_50,
                        border=ft.Border.all(1, ft.Colors.GREY_200),
                        border_radius=12,
                    )
                )
            section("Daftar jurnal", journal_rows or [ft.Text("Belum ada jurnal.")])

            notifications = load_data("/notifications", {"user_id": user["id"]})
            section("Notifikasi", [
                ft.Text(
                    "\n".join(f"{n['title']}: {n['message']}" for n in notifications)
                    or "Belum ada notifikasi."
                )
            ])

        elif role == "teacher":
            current_schedule_area = ft.Column(spacing=6)
            current_slot_data = {"slot": None}
            quick_material = field("Materi pembelajaran", multiline=True, width=600)
            quick_start = field("Jam mulai aktual (HH:MM)", "")
            quick_end = field("Jam selesai aktual (HH:MM)", "")
            quick_attendance_area = ft.Column(spacing=8)
            quick_attendance_state = {
                "session_id": None, "slot_id": None, "slot": None,
            }
            quick_attendance_rows = []
            quick_attendance_status_options = [
                ft.DropdownOption(key="PRESENT", text="Hadir"),
                ft.DropdownOption(key="SICK", text="Sakit"),
                ft.DropdownOption(key="PERMITTED", text="Izin"),
                ft.DropdownOption(key="DISPENSED", text="Dispensasi"),
                ft.DropdownOption(key="ABSENT", text="Alpa"),
            ]

            def load_quick_attendance(session_id, slot):
                quick_attendance_state["session_id"] = session_id
                quick_attendance_state["slot_id"] = slot["slot_id"]
                quick_attendance_state["slot"] = slot
                quick_attendance_rows.clear()
                quick_attendance_area.controls.clear()

                try:
                    roster = api.get(f"/classes/{slot['class_id']}/roster")
                    existing = api.get(
                        f"/journal-sessions/{session_id}/class-attendance"
                    )
                except Exception as error:
                    quick_attendance_area.controls.append(
                        ft.Text(
                            f"Gagal memuat data absensi: {error}. "
                            "Sesi sudah dibuat; gunakan tombol muat ulang absensi."
                        )
                    )
                    quick_attendance_area.controls.append(
                        button("Muat ulang absensi", refresh_quick_attendance)
                    )
                    notify(str(error), True)
                    page.update()
                    return

                recorded = {
                    item["attendance_number"] for item in existing
                    if item["slot_id"] == slot["slot_id"]
                }
                active_roster = [
                    item for item in roster if item["is_active"]
                ]
                quick_attendance_area.controls.append(
                    ft.Text(
                        f"Absensi {slot['class_name']} • JP {slot['jp_number']} "
                        f"• Sudah tercatat {len(recorded)}/{len(active_roster)} nomor"
                    )
                )

                for item in active_roster:
                    number = item["attendance_number"]
                    if number in recorded:
                        continue
                    status_choice = ft.Dropdown(
                        width=responsive_width(320),
                        value="PRESENT",
                        options=quick_attendance_status_options,
                    )
                    quick_attendance_rows.append((number, status_choice))
                    quick_attendance_area.controls.append(
                        ft.Row([
                            ft.Text(f"No. Absen {number}"),
                            status_choice,
                        ], wrap=True)
                    )

                if not quick_attendance_rows:
                    quick_attendance_area.controls.append(
                        ft.Text("Semua nomor absen aktif sudah tercatat.")
                    )
                else:
                    quick_attendance_area.controls.append(
                        button("Simpan absensi kelas", save_quick_attendance, True)
                    )
                page.update()

            def refresh_quick_attendance(_=None):
                session_id = quick_attendance_state["session_id"]
                slot = quick_attendance_state["slot"]
                if not session_id or not slot:
                    notify("Belum ada sesi yang dapat dimuat ulang.", True)
                    return
                load_quick_attendance(session_id, slot)

            def save_quick_attendance(_):
                try:
                    session_id = quick_attendance_state["session_id"]
                    slot_id = quick_attendance_state["slot_id"]
                    if not session_id or not slot_id:
                        raise RuntimeError("Buat sesi pembelajaran terlebih dahulu.")
                    if not quick_attendance_rows:
                        raise RuntimeError("Tidak ada nomor absen baru yang perlu dicatat.")
                    api.post(
                        f"/journal-sessions/{session_id}/class-attendance",
                        {
                            "slot_id": slot_id,
                            "teacher_id": user["id"],
                            "records": [
                                {
                                    "attendance_number": number,
                                    "attendance_status": status.value,
                                }
                                for number, status in quick_attendance_rows
                            ],
                        },
                    )
                    notify(
                        f"Absensi {len(quick_attendance_rows)} nomor berhasil disimpan."
                    )
                    slot = quick_attendance_state["slot"]
                    if slot:
                        load_quick_attendance(session_id, slot)
                except Exception as error:
                    notify(str(error), True)

            schedule_refresh_status = ft.Text(
                "Pembaruan otomatis aktif setiap 30 detik.",
                size=12,
                color=ft.Colors.GREY_700,
            )

            def display_teacher_schedule(result):
                current_schedule_area.controls.clear()
                current = result.get("current_slot")
                current_slot_data["slot"] = current
                if current:
                    current_schedule_area.controls.append(
                        ft.Container(
                            content=ft.Column(
                                [
                                    ft.Text(
                                        f"SEDANG BERLANGSUNG • JP {current['jp_number']}",
                                        size=13,
                                        weight=ft.FontWeight.BOLD,
                                        color=ft.Colors.BLUE_800,
                                    ),
                                    ft.Text(
                                        current["class_name"],
                                        size=22,
                                        weight=ft.FontWeight.BOLD,
                                    ),
                                    ft.Text(
                                        current["subject_name"] or "Mapel belum diatur",
                                        color=ft.Colors.GREY_700,
                                    ),
                                    ft.Row(
                                        [
                                            metric_card(
                                                "Waktu",
                                                f"{current['start_time']}-{current['end_time']}",
                                            ),
                                            metric_card(
                                                "Status jurnal",
                                                current["journal_status"],
                                            ),
                                        ],
                                        wrap=True,
                                        spacing=10,
                                    ),
                                ],
                                spacing=8,
                            ),
                            padding=18,
                            bgcolor=ft.Colors.BLUE_50,
                            border=ft.Border.all(1, ft.Colors.BLUE_100),
                            border_radius=14,
                        )
                    )
                else:
                    current_schedule_area.controls.append(
                        ft.Container(
                            content=ft.Text(
                                "Tidak ada JP yang sedang berlangsung pada jadwal Anda.",
                                color=ft.Colors.GREY_700,
                            ),
                            padding=16,
                            bgcolor=ft.Colors.GREY_100,
                            border_radius=12,
                        )
                    )
                current_schedule_area.controls.append(
                    ft.Text(
                        f"Waktu server: {result['current_date']} "
                        f"{result['current_time']} WIB",
                        size=12,
                        color=ft.Colors.GREY_600,
                    )
                )
                for item in result.get("today_slots", []):
                    state_label = {
                        "CURRENT": "SEDANG BERLANGSUNG",
                        "UPCOMING": "SELANJUTNYA",
                        "FINISHED": "SELESAI",
                    }.get(item["state"], item["state"])
                    current_schedule_area.controls.append(
                        ft.Container(
                            content=ft.Row(
                                [
                                    ft.Text(
                                        f"{item['start_time']}-{item['end_time']}",
                                        weight=ft.FontWeight.BOLD,
                                    ),
                                    ft.Column(
                                        [
                                            ft.Text(
                                                f"JP {item['jp_number'] or '-'} • {item['class_name']}",
                                                weight=ft.FontWeight.BOLD,
                                            ),
                                            ft.Text(
                                                item["subject_name"] or "Mapel belum diatur",
                                                size=12,
                                                color=ft.Colors.GREY_700,
                                            ),
                                        ],
                                        spacing=2,
                                        expand=True,
                                    ),
                                    ft.Text(state_label, size=11),
                                ],
                                vertical_alignment=ft.CrossAxisAlignment.CENTER,
                                wrap=True,
                            ),
                            padding=12,
                            bgcolor=(
                                ft.Colors.BLUE_50
                                if item["state"] == "CURRENT"
                                else ft.Colors.GREY_50
                            ),
                            border_radius=10,
                        )
                    )
                schedule_refresh_status.value = (
                    "Pembaruan otomatis aktif setiap 30 detik."
                )
                page.update()

            def refresh_teacher_current_schedule(_=None):
                try:
                    result = api.get("/teachers/me/current-schedule")
                    display_teacher_schedule(result)
                except Exception as error:
                    notify(str(error), True)

            async def refresh_teacher_schedule_periodically():
                while api.token:
                    await asyncio.sleep(30)
                    if not api.token:
                        break
                    try:
                        result = await asyncio.to_thread(
                            api.get, "/teachers/me/current-schedule"
                        )
                        display_teacher_schedule(result)
                    except Exception:
                        schedule_refresh_status.value = (
                            "Pembaruan otomatis gagal. Coba tekan tombol perbarui."
                        )
                        try:
                            page.update()
                        except Exception:
                            break

            def start_current_lesson(_):
                try:
                    current = current_slot_data["slot"]
                    if not current:
                        raise RuntimeError("Tidak ada JP aktif pada jadwal Anda.")
                    if current["session_id"]:
                        raise RuntimeError("JP ini sudah memiliki sesi pembelajaran.")
                    if not quick_material.value.strip():
                        raise RuntimeError("Isi materi pembelajaran terlebih dahulu.")
                    result = api.post("/teachers/me/current-session", {
                        "slot_id": current["slot_id"],
                        "material": quick_material.value.strip(),
                        "actual_start_time": quick_start.value.strip() or None,
                        "actual_end_time": quick_end.value.strip() or None,
                    })
                    notify(
                        f"Sesi berhasil dibuat: {current['class_name']} • "
                        f"{current['subject_name']} • JP {current['jp_number']}. "
                        "Lanjutkan dengan mengisi absensi di bawah."
                    )
                    load_quick_attendance(result["id"], current)
                    quick_material.value = ""
                    refresh_teacher_current_schedule()
                except Exception as error:
                    notify(str(error), True)

            section("Jadwal mengajar hari ini", [
                ft.Text("Jadwal dibaca otomatis berdasarkan waktu WIB dan penugasan guru."),
                button("Perbarui jadwal sekarang", refresh_teacher_current_schedule, True),
                schedule_refresh_status,
                current_schedule_area,
                ft.Text("Mulai sesi dari JP yang sedang berlangsung. Kelas dan mapel diambil otomatis dari jadwal."),
                quick_material,
                ft.Row([quick_start, quick_end], wrap=True),
                button("Mulai / simpan sesi JP aktif", start_current_lesson, True),
                ft.Divider(),
                ft.Text("Langkah berikutnya: absensi kelas", weight=ft.FontWeight.BOLD),
                quick_attendance_area,
            ])
            refresh_teacher_current_schedule()
            page.run_task(refresh_teacher_schedule_periodically)

            duty_rosters = load_data("/duty-rosters", {"duty_date": str(date.today())})
            is_duty_teacher = any(
                roster["teacher_user_id"] == user["id"]
                for roster in duty_rosters
            )
            inbox = load_data("/reviews/inbox") if is_duty_teacher else []
            notifications = load_data("/notifications", {"user_id": user["id"]})
            section("Notifikasi", [
                ft.Text(
                    "\n".join(f"{n['title']}: {n['message']}" for n in notifications)
                    or "Belum ada notifikasi."
                )
            ])

            review_controls = []
            for journal in inbox:
                classes = load_data("/classes")
                class_label = next(
                    (c["name"] for c in classes if c["id"] == journal["class_id"]),
                    f"Kelas {journal['class_id']}",
                )
                review_card_controls = [
                    ft.Row(
                        [
                            ft.Text(
                                f"{class_label} • {journal['journal_date']}",
                                weight=ft.FontWeight.BOLD,
                            ),
                            ft.Chip(label=ft.Text(journal["status"])),
                        ],
                        wrap=True,
                    ),
                    ft.Text(
                        f"Nomor jurnal: #{journal['id']}",
                        size=12,
                        color=ft.Colors.GREY_600,
                    ),
                ]
                detail_area = ft.Column(spacing=4)

                def show_journal_detail(
                    _, class_id=journal["class_id"],
                    journal_date=journal["journal_date"],
                    target=detail_area,
                ):
                    try:
                        detail = api.get(
                            f"/dashboard/classes/{class_id}",
                            {"report_date": journal_date},
                        )
                        lines = [
                            f"Status jurnal: {detail['journal_status']}",
                            f"Jumlah sesi: {detail['total_sessions']}",
                            "Rekap kehadiran: " + ", ".join(
                                f"{key}: {value}"
                                for key, value in detail["attendance_counts"].items()
                            ),
                        ]
                        for session in detail["sessions"]:
                            lines.extend([
                                f"JP {', '.join(map(str, session['jp_numbers']))} • "
                                f"{session['subject_name']} • {session['teacher_name']}",
                                f"Materi: {session['material']}",
                                f"Waktu aktual: {session['actual_start_time']}-"
                                f"{session['actual_end_time']}",
                                "Absensi: " + ", ".join(
                                    f"{key}: {value}"
                                    for key, value in session["attendance_counts"].items()
                                ),
                            ])
                        if detail["reviews"]:
                            lines.append("Riwayat pemeriksaan:")
                            lines.extend(
                                f"{item['decision']} • {item['reviewer_name']} • "
                                f"{item['notes'] or '-'}"
                                for item in detail["reviews"]
                            )
                        target.controls = [ft.Text(line) for line in lines]
                        page.update()
                    except Exception as error:
                        notify(str(error), True)

                review_card_controls.extend([
                    button("Lihat detail jurnal", show_journal_detail),
                    detail_area,
                ])
                note = field(f"Catatan jurnal #{journal['id']}", width=600)

                def review(_, journal_id=journal["id"], decision="APPROVE", note_field=note):
                    try:
                        api.post(f"/journals/{journal_id}/review", {
                            "reviewer_user_id": user["id"],
                            "decision": decision,
                            "notes": note_field.value.strip() or None,
                        })
                        notify(f"Jurnal #{journal_id} selesai diperiksa.")
                        show_home(user)
                    except Exception as error:
                        notify(str(error), True)

                review_card_controls.extend([
                    note,
                    ft.Row(
                        [
                            button("Setujui", lambda e, j=journal["id"], n=note: review(e, j, "APPROVE", n), True),
                            button("Minta revisi", lambda e, j=journal["id"], n=note: review(e, j, "REQUEST_REVISION", n)),
                            button("Tolak", lambda e, j=journal["id"], n=note: review(e, j, "REJECT", n)),
                        ],
                        wrap=True,
                    ),
                ])
                review_controls.append(
                    ft.Container(
                        content=ft.Column(review_card_controls, spacing=10),
                        padding=16,
                        bgcolor=ft.Colors.GREY_50,
                        border=ft.Border.all(1, ft.Colors.GREY_200),
                        border_radius=12,
                    )
                )
            section("Antrean pemeriksaan guru piket", review_controls or [
                ft.Text(
                    "Tidak ada jurnal yang menunggu pemeriksaan."
                    if is_duty_teacher
                    else "Kamu tidak dijadwalkan sebagai guru piket hari ini. Fitur mengajar tetap tersedia."
                )
            ])

            classes = load_data("/classes")
            class_names = {item["id"]: item["name"] for item in classes}
            journals = load_data("/journals")
            journal_options = [
                ft.DropdownOption(
                    key=str(item["id"]),
                    text=(
                        f"#{item['id']} • {class_names.get(item['class_id'], 'Kelas')} • "
                        f"{item['journal_date']} • {item['status']}"
                    ),
                )
                for item in journals if item["status"] == "DRAFT"
            ]
            journal_choice = ft.Dropdown(
                label="Jurnal kelas", width=responsive_width(320), options=journal_options,
            )
            material = field("Materi pembelajaran", multiline=True, width=600)
            start_time = field("Jam mulai aktual", "07:00")
            end_time = field("Jam selesai aktual", "07:45")
            slot_checks = []
            schedule_info = ft.Column(spacing=4)

            def load_journal_slots(_):
                slot_checks.clear()
                schedule_info.controls.clear()
                if not journal_choice.value:
                    notify("Pilih jurnal terlebih dahulu.", True)
                    return
                selected_journal = next(
                    item for item in journals if item["id"] == int(journal_choice.value)
                )
                schedule = load_data(
                    f"/classes/{selected_journal['class_id']}/daily-schedule",
                    {"on_date": selected_journal["journal_date"]},
                    fallback={},
                )
                for slot in schedule.get("slots", []):
                    if slot["slot_type"] != "LESSON" or slot["jp_number"] is None:
                        continue
                    label = (
                        f"JP {slot['jp_number']} • {slot['start_time']}-{slot['end_time']} • "
                        f"{slot['subject_name'] or 'Mapel belum diatur'} • "
                        f"{slot['scheduled_teacher_name'] or 'Guru belum diatur'}"
                    )
                    check = ft.Checkbox(
                        label=label, value=False, data=slot["slot_id"]
                    )
                    slot_checks.append(check)
                    schedule_info.controls.append(check)
                if not slot_checks:
                    schedule_info.controls.append(
                        ft.Text("Tidak ada slot pelajaran pada tanggal jurnal ini.")
                    )
                page.update()

            def create_session(_):
                try:
                    if not journal_choice.value:
                        raise RuntimeError("Pilih jurnal terlebih dahulu.")
                    selected_slots = [
                        int(check.data) for check in slot_checks if check.value
                    ]
                    if not selected_slots:
                        raise RuntimeError("Pilih minimal satu JP.")
                    result = api.post(
                        f"/journals/{int(journal_choice.value)}/sessions",
                        {
                            "slot_ids": selected_slots,
                            "teacher_id": user["id"],
                            "material": material.value.strip(),
                            "actual_start_time": start_time.value.strip(),
                            "actual_end_time": end_time.value.strip(),
                        },
                    )
                    notify(f"Sesi pembelajaran berhasil dibuat. ID sesi: {result['id']}")
                    load_sessions(None)
                except Exception as error:
                    notify(str(error), True)

            section("Isi sesi pembelajaran", [
                ft.Text("Pilih jurnal, muat jadwal, lalu centang satu atau beberapa JP berurutan."),
                journal_choice, button("Muat jadwal JP", load_journal_slots),
                schedule_info, material,
                ft.Row([start_time, end_time], wrap=True),
                button("Simpan sesi", create_session, True),
            ])

            session_choice = ft.Dropdown(
                label="Sesi pembelajaran", width=responsive_width(320), options=[],
            )
            attendance_slot = ft.Dropdown(
                label="JP untuk absensi", width=responsive_width(320), options=[],
            )
            attendance_form = ft.Column(spacing=6)
            attendance_rows = []
            attendance_status_options = [
                ft.DropdownOption(key="PRESENT", text="Hadir"),
                ft.DropdownOption(key="SICK", text="Sakit"),
                ft.DropdownOption(key="PERMITTED", text="Izin"),
                ft.DropdownOption(key="DISPENSED", text="Dispensasi"),
                ft.DropdownOption(key="ABSENT", text="Alpa"),
            ]
            loaded_sessions = []

            def load_sessions(_):
                session_choice.options = []
                attendance_slot.options = []
                attendance_form.controls.clear()
                attendance_rows.clear()
                loaded_sessions.clear()
                if not journal_choice.value:
                    page.update()
                    return
                try:
                    loaded_sessions.extend(
                        api.get(f"/journals/{int(journal_choice.value)}/sessions")
                    )
                except Exception as error:
                    attendance_form.controls.append(
                        ft.Text(f"Gagal memuat sesi: {error}")
                    )
                    notify(str(error), True)
                    page.update()
                    return
                session_choice.options = [
                    ft.DropdownOption(
                        key=str(item["id"]),
                        text=f"Sesi #{item['id']} • {item['subject_name']} • JP {', '.join(map(str, item['jp_numbers']))}",
                    )
                    for item in loaded_sessions
                ]
                if loaded_sessions:
                    session_choice.value = str(loaded_sessions[-1]["id"])
                    load_session_options(None)
                page.update()

            def load_session_options(_):
                selected = next(
                    (item for item in loaded_sessions
                     if str(item["id"]) == session_choice.value),
                    None,
                )
                if selected is None:
                    attendance_slot.options = []
                    attendance_form.controls = [ft.Text("Pilih sesi terlebih dahulu.")]
                    attendance_rows.clear()
                    page.update()
                    return
                attendance_slot.options = [
                    ft.DropdownOption(
                        key=str(slot_id), text=f"JP {jp_number}"
                    )
                    for slot_id, jp_number in zip(
                        selected["slot_ids"], selected["jp_numbers"]
                    )
                ]
                valid_slot_ids = [option.key for option in attendance_slot.options]
                if attendance_slot.value not in valid_slot_ids:
                    attendance_slot.value = (
                        attendance_slot.options[0].key
                        if attendance_slot.options else None
                    )
                selected_journal = next(
                    item for item in journals if item["id"] == int(journal_choice.value)
                )
                try:
                    roster = api.get(
                        f"/classes/{selected_journal['class_id']}/roster"
                    )
                    existing_records = api.get(
                        f"/journal-sessions/{selected['id']}/class-attendance"
                    )
                except Exception as error:
                    attendance_rows.clear()
                    attendance_form.controls = [
                        ft.Text(
                            f"Gagal memuat roster atau absensi: {error}. "
                            "Tekan Muat / perbarui daftar sesi untuk mencoba lagi."
                        )
                    ]
                    notify(str(error), True)
                    page.update()
                    return

                recorded_numbers = {
                    item["attendance_number"] for item in existing_records
                    if item["slot_id"] == int(attendance_slot.value)
                }
                attendance_rows.clear()
                attendance_form.controls.clear()
                if recorded_numbers:
                    attendance_form.controls.append(
                        ft.Text(
                            f"Sudah tercatat: {len(recorded_numbers)} dari {len(roster)} nomor absen."
                        )
                    )
                for roster_item in roster:
                    number = roster_item["attendance_number"]
                    if not roster_item["is_active"] or number in recorded_numbers:
                        continue
                    status_choice = ft.Dropdown(
                        width=responsive_width(320), value="PRESENT",
                        options=attendance_status_options,
                    )
                    attendance_rows.append((number, status_choice))
                    attendance_form.controls.append(
                        ft.Row([
                            ft.Text(f"No. Absen {number}"),
                            status_choice,
                        ], wrap=True)
                    )
                if not attendance_rows:
                    attendance_form.controls.append(
                        ft.Text("Semua nomor absen aktif sudah tercatat untuk JP ini.")
                    )
                page.update()

            session_choice.on_change = load_session_options
            attendance_slot.on_change = load_session_options

            def save_attendance(_):
                try:
                    if not session_choice.value or not attendance_slot.value:
                        raise RuntimeError("Pilih sesi dan JP terlebih dahulu.")
                    if not attendance_rows:
                        raise RuntimeError("Tidak ada siswa baru yang perlu dicatat.")
                    api.post(
                        f"/journal-sessions/{int(session_choice.value)}/class-attendance",
                        {
                            "slot_id": int(attendance_slot.value),
                            "teacher_id": user["id"],
                            "records": [
                                {
                                    "attendance_number": attendance_number,
                                    "attendance_status": status_choice.value,
                                }
                                for attendance_number, status_choice in attendance_rows
                            ],
                        },
                    )
                    notify(f"Absensi {len(attendance_rows)} siswa berhasil disimpan.")
                    load_session_options(None)
                except Exception as error:
                    notify(str(error), True)

            section("Input absensi siswa", [
                ft.Text("Daftar sesi, JP, dan siswa diambil dari jurnal yang dipilih."),
                button("Muat / perbarui daftar sesi", load_sessions),
                session_choice, attendance_slot, attendance_form,
                button("Simpan absensi seluruh siswa", save_attendance, True),
            ])

        else:
            section("Akun tidak dikenali", [
                ft.Text("Role akun ini belum didukung oleh tampilan JejakKBM.")
            ])

        if sections:
            content_area = ft.Column(
                controls=[sections[0][1]],
                spacing=16,
                scroll=ft.ScrollMode.AUTO,
                expand=True,
            )
            navigation_buttons = []

            def select_section(index):
                content_area.controls = [sections[index][1]]
                for button_index, nav_button in enumerate(navigation_buttons):
                    nav_button.style = ft.ButtonStyle(
                        bgcolor=(
                            ft.Colors.BLUE_700
                            if button_index == index
                            else ft.Colors.GREY_100
                        ),
                        color=(
                            ft.Colors.WHITE
                            if button_index == index
                            else ft.Colors.GREY_800
                        ),
                    )
                if page.width and page.width < 720:
                    section_selector.value = str(index)
                page.update()

            admin_groups = {
                "Ringkasan hari ini": "Ringkasan",
                "Data pengguna": "Pengguna",
                "Tambah akun admin": "Pengguna",
                "Buat akun guru dan kode guru": "Pengguna",
                "Daftar dan pengelolaan akun": "Pengguna",
                "Kelas dan akun petugas kelas": "Data master",
                "Daftar kelas": "Data master",
                "Pengelolaan mata pelajaran": "Data master",
                "Editor jadwal mingguan": "Jadwal",
                "Penugasan guru piket": "Jadwal",
                "Rekap absensi per nomor absen": "Laporan",
                "Rekap pelaksanaan KBM": "Laporan",
            }
            officer_groups = {
                "Ringkasan tugas": "Ringkasan",
                "Buat jurnal harian": "Jurnal",
                "Daftar jurnal": "Jurnal",
                "Notifikasi": "Pemberitahuan",
            }
            teacher_groups = {
                "Jadwal mengajar hari ini": "Kegiatan mengajar",
                "Isi sesi pembelajaran": "Kegiatan mengajar",
                "Input absensi siswa": "Kegiatan mengajar",
                "Antrean pemeriksaan guru piket": "Pemeriksaan jurnal",
                "Notifikasi": "Pemberitahuan",
            }
            group_map = {
                "admin": admin_groups,
                "class_officer": officer_groups,
                "teacher": teacher_groups,
            }.get(role, {})
            sidebar_controls = [
                ft.Text(
                    "MENU UTAMA",
                    size=11,
                    weight=ft.FontWeight.BOLD,
                    color=ft.Colors.GREY_600,
                )
            ]
            previous_group = None

            for index, (title, _) in enumerate(sections):
                group_name = group_map.get(title, "Lainnya")
                if group_name != previous_group:
                    sidebar_controls.append(
                        ft.Container(
                            content=ft.Text(
                                group_name.upper(),
                                size=10,
                                weight=ft.FontWeight.BOLD,
                                color=ft.Colors.BLUE_800,
                            ),
                            padding=ft.Padding.only(left=8, top=10, bottom=2),
                        )
                    )
                    previous_group = group_name

                nav_button = ft.Button(
                    title,
                    width=210,
                    on_click=lambda _, selected=index: select_section(selected),
                    style=ft.ButtonStyle(
                        bgcolor=(
                            ft.Colors.BLUE_700
                            if index == 0
                            else ft.Colors.GREY_100
                        ),
                        color=(
                            ft.Colors.WHITE
                            if index == 0
                            else ft.Colors.GREY_800
                        ),
                    ),
                )
                navigation_buttons.append(nav_button)
                sidebar_controls.append(nav_button)

            divider = ft.Divider(color=ft.Colors.GREY_200)
            dashboard_height = max((page.height or 800) - 180, 320)

            if (page.width or 1024) < 720:
                section_selector = ft.Dropdown(
                    label="Pilih halaman",
                    value="0",
                    width=responsive_width(320),
                    options=[
                        ft.DropdownOption(key=str(i), text=title)
                        for i, (title, _) in enumerate(sections)
                    ],
                    on_change=lambda event: select_section(int(event.control.value)),
                )
                body = ft.Column(
                    [
                        section_selector,
                        ft.Container(
                            content=content_area,
                            height=max(dashboard_height - 76, 240),
                        ),
                    ],
                    spacing=12,
                    height=dashboard_height,
                )
            else:
                sidebar = ft.Container(
                    content=ft.Column(
                        sidebar_controls,
                        spacing=7,
                        scroll=ft.ScrollMode.AUTO,
                    ),
                    width=230,
                    height=dashboard_height,
                    padding=12,
                    bgcolor=ft.Colors.WHITE,
                    border=ft.Border.all(1, ft.Colors.GREY_200),
                    border_radius=16,
                )
                content_panel = ft.Container(
                    content=content_area,
                    expand=True,
                    height=dashboard_height,
                )
                body = ft.Row(
                    [sidebar, content_panel],
                    spacing=18,
                    vertical_alignment=ft.CrossAxisAlignment.STRETCH,
                    height=dashboard_height,
                )

            # Struktur ini sengaja mengikuti layout diagnostik yang sudah
            # terbukti tampil: header, divider, dan body menjadi kontrol page
            # secara langsung, tanpa root Column tambahan.
            page.add(header, divider, body)

        page.update()

    show_login()


if __name__ == "__main__":
    # Untuk penggunaan lokal, bind dan buka browser melalui loopback.
    # Akses LAN/Android akan dikonfigurasi terpisah pada track deployment.
    ft.run(main, name="JejakKBM", host="127.0.0.1", port=8550, view=ft.AppView.WEB_BROWSER)
