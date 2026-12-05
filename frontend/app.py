"""Antarmuka JejakKBM menggunakan Python dan Flet."""

import asyncio
from datetime import date
from pathlib import Path

import flet as ft

from frontend.api import ApiClient, save_api_url
from frontend.schedule_excel import export_schedule_xlsx, import_schedule_xlsx


SCHOOL_JP_TIMES = {
    1: ("07:00", "07:45"),
    2: ("07:45", "08:30"),
    3: ("08:30", "09:15"),
    4: ("09:15", "10:00"),
    5: ("10:15", "11:00"),
    6: ("11:00", "11:45"),
    7: ("11:45", "12:30"),
    8: ("13:00", "13:40"),
    9: ("13:40", "14:20"),
    10: ("14:20", "15:00"),
    11: ("15:00", "15:40"),
}
FIXED_BREAKS = (("10:00", "10:15"), ("12:30", "13:00"))


def available_schedule_jp_numbers(day):
    """Return editable JP numbers after excluding fixed school activities."""
    reserved = {1} if day == "Monday" else {1, 2} if day == "Friday" else set()
    return [number for number in SCHOOL_JP_TIMES if number not in reserved]


def suggest_next_schedule_values(slots, day=None):
    """Suggest the next editable JP, skipping fixed school activities."""
    next_order = max((slot["slot_order"] for slot in slots), default=0) + 1
    jp_numbers = {
        slot["jp_number"] for slot in slots
        if slot.get("jp_number") is not None
    }
    next_jp = next(
        (number for number in available_schedule_jp_numbers(day)
         if number not in jp_numbers),
        None,
    )
    if next_jp is None:
        raise ValueError("Tidak ada JP reguler tersisa untuk hari ini.")
    start_time, end_time = SCHOOL_JP_TIMES[next_jp]
    return {
        "slot_order": next_order,
        "jp_number": next_jp,
        "start_time": start_time,
        "end_time": end_time,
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
        if jp is None:
            errors.append(f"{day}: setiap slot kelas wajib terhubung ke nomor JP.")
        if slot["slot_type"] not in {"LESSON", "FREE"}:
            errors.append(f"{day}: jenis slot hanya boleh Pelajaran atau Kosong.")
        if jp is not None and slot["slot_order"] != jp:
            errors.append(f"{day}: urutan slot harus sama dengan nomor JP.")
        if day == "Monday" and jp == 1:
            errors.append("Senin JP 1 dicadangkan untuk Apel sistem.")
        if day == "Friday" and jp in (1, 2):
            errors.append("Jumat JP 1-2 dicadangkan untuk Kokurikuler sistem.")
        if slot["slot_type"] != "LESSON" and (
            slot.get("teacher_id") or slot.get("subject_id")
        ):
            errors.append(f"{day}: guru/mapel hanya boleh dipasang pada slot LESSON.")
        if jp is not None:
            jp_key = (day, jp)
            if jp_key in seen_jp:
                errors.append(f"{day}: JP {jp} duplikat.")
            seen_jp.add(jp_key)
            expected_time = SCHOOL_JP_TIMES.get(jp)
            if expected_time and (
                slot["start_time"], slot["end_time"]
            ) != expected_time:
                errors.append(
                    f"{day}: JP {jp} wajib pukul "
                    f"{expected_time[0]}-{expected_time[1]}."
                )
        if slot["slot_type"] == "BREAK" and (
            jp is not None
            or (slot["start_time"], slot["end_time"]) not in FIXED_BREAKS
        ):
            errors.append(
                f"{day}: istirahat harus mengikuti waktu tetap "
                "10:00-10:15 atau 12:30-13:00."
            )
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
            if jp is not None:
                expected_duration = 45 if jp <= 7 else 40
                if end_total - start_total != expected_duration:
                    errors.append(
                        f"{day}: JP {jp} harus berdurasi {expected_duration} menit."
                    )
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


def prepare_teacher_account_payload(username, full_name, teacher_code, password):
    """Normalize and validate the exact payload sent by the teacher-account form."""
    payload = {
        "username": (username or "").strip(),
        "full_name": (full_name or "").strip(),
        "teacher_code": (teacher_code or "").strip(),
        "password": password or "",
    }
    limits = (
        ("username", 3, 50, "Username guru"),
        ("full_name", 2, 100, "Nama lengkap guru"),
        ("teacher_code", 2, 30, "Kode guru"),
        ("password", 8, 128, "Password guru"),
    )
    for key, minimum, maximum, label in limits:
        length = len(payload[key])
        if length < minimum:
            raise ValueError(f"{label} minimal {minimum} karakter.")
        if length > maximum:
            raise ValueError(f"{label} maksimal {maximum} karakter.")
    return payload


def summarize_teacher_assignments(teacher_user_ids, classes, schedules_by_class):
    """Summarize weekly subject, class, and JP assignments per teacher user ID."""
    summaries = {
        user_id: {"subjects": set(), "classes": set(), "jp_count": 0}
        for user_id in teacher_user_ids
    }
    class_names = {item["id"]: item["name"] for item in classes}
    for class_id, slots in schedules_by_class.items():
        for slot in slots:
            teacher_id = slot.get("teacher_id")
            summary = summaries.get(teacher_id)
            if summary is None or slot.get("slot_type") != "LESSON":
                continue
            if slot.get("jp_number") is None:
                continue
            summary["jp_count"] += 1
            if slot.get("subject_name"):
                summary["subjects"].add(slot["subject_name"])
            if class_id in class_names:
                summary["classes"].add(class_names[class_id])
    return {
        user_id: {
            "subjects": sorted(summary["subjects"]),
            "classes": sorted(summary["classes"]),
            "jp_count": summary["jp_count"],
        }
        for user_id, summary in summaries.items()
    }


def build_exception_attendance_form(
    api, page, notify, session_id, slot_id, teacher_id,
    roster, existing, on_saved, width=320, combined_session=False,
    four_fields=False,
):
    """UI absensi berbasis pengecualian; satu konfirmasi mengunci seluruh JP."""
    active_numbers = sorted(
        item["attendance_number"] for item in roster if item.get("is_active", True)
    )
    if existing:
        counts = {}
        for item in existing:
            status_name = item["attendance_status"]
            counts[status_name] = counts.get(status_name, 0) + 1
        summary = ", ".join(
            f"{name}: {count}" for name, count in sorted(counts.items())
        )
        return ft.Column([
            ft.Text(
                (
                    f"Absensi sesi terkunci: {len(existing)} catatan JP tersimpan."
                    if combined_session else
                    f"Absensi terkunci: {len(existing)}/{len(active_numbers)} nomor sudah dikonfirmasi."
                ),
                weight=ft.FontWeight.BOLD,
            ),
            ft.Text(summary or "Semua nomor hadir.", color=ft.Colors.GREY_700),
        ], spacing=6)

    exceptions = {}
    number_field = ft.TextField(label="Nomor absen", width=140)
    status_field = ft.Dropdown(
        label="Status pengecualian",
        width=width,
        options=[
            ft.DropdownOption(key="SICK", text="Sakit"),
            ft.DropdownOption(key="PERMITTED", text="Izin"),
            ft.DropdownOption(key="DISPENSED", text="Dispensasi"),
            ft.DropdownOption(key="ABSENT", text="Alpa"),
        ],
    )
    exception_list = ft.Column(spacing=3)
    status_labels = {
        "SICK": "Sakit",
        "PERMITTED": "Izin",
        "DISPENSED": "Dispensasi",
        "ABSENT": "Alpa",
    }
    confirmation = ft.Checkbox(
        label="Saya sudah memeriksa seluruh nomor absen; nomor yang tidak dicantumkan dianggap hadir.",
        value=False,
    )
    combined_status_fields = {
        "SICK": ft.TextField(label="Nomor absen Sakit (pisahkan koma)", width=width),
        "PERMITTED": ft.TextField(label="Nomor absen Izin (pisahkan koma)", width=width),
        "DISPENSED": ft.TextField(label="Nomor absen Dispensasi (pisahkan koma)", width=width),
        "ABSENT": ft.TextField(label="Nomor absen Alfa (pisahkan koma)", width=width),
    }

    def render_exceptions():
        exception_list.controls = [
            ft.Text(
                f"No. {number}: {status_labels[status_code]}",
                size=12,
            )
            for number, status_code in sorted(exceptions.items())
        ]

    def add_exception(_):
        try:
            number = int((number_field.value or "").strip())
        except ValueError:
            notify("Nomor absen harus berupa angka.", True)
            return
        if number not in active_numbers:
            notify("Nomor absen tidak termasuk roster aktif kelas ini.", True)
            return
        if number in exceptions:
            notify("Nomor tersebut sudah dimasukkan sebagai pengecualian.", True)
            return
        if not status_field.value:
            notify("Pilih status untuk nomor absen tersebut.", True)
            return
        exceptions[number] = status_field.value
        render_exceptions()
        number_field.value = ""
        status_field.value = None
        page.update()

    def save_attendance(_):
        if combined_session or four_fields:
            exceptions.clear()
            seen_numbers = set()
            for status_code, input_field in combined_status_fields.items():
                raw_value = (input_field.value or "").replace(";", ",")
                for token in raw_value.split(","):
                    token = token.strip()
                    if not token:
                        continue
                    try:
                        number = int(token)
                    except ValueError:
                        notify(f"Nomor absen '{token}' harus berupa angka.", True)
                        return
                    if number not in active_numbers:
                        notify(f"Nomor absen {number} tidak terdaftar di kelas ini.", True)
                        return
                    if number in seen_numbers:
                        notify(f"Nomor absen {number} dimasukkan lebih dari satu kategori.", True)
                        return
                    seen_numbers.add(number)
                    exceptions[number] = status_code
        if not confirmation.value:
            notify("Centang konfirmasi setelah memeriksa seluruh nomor absen.", True)
            return
        try:
            payload = {
                "confirmed": True,
                "records": [
                    {
                        "attendance_number": number,
                        "attendance_status": status_name,
                    }
                    for number, status_name in sorted(exceptions.items())
                ],
            }
            if combined_session:
                api.post(
                    f"/journal-sessions/{session_id}/class-attendance/combined",
                    payload,
                )
            else:
                api.post(
                    f"/journal-sessions/{session_id}/class-attendance",
                    {
                        **payload,
                        "slot_id": slot_id,
                        "teacher_id": teacher_id,
                    },
                )
            notify(
                f"Absensi dikonfirmasi: {len(exceptions)} pengecualian, "
                f"{len(active_numbers) - len(exceptions)} hadir"
                + (" untuk seluruh JP sesi." if combined_session else ".")
            )
            on_saved()
        except Exception as error:
            notify(str(error), True)

    return ft.Column([
        ft.Text(
            f"Jumlah siswa terdaftar: {len(active_numbers)}. Masukkan nomor yang Sakit, Izin, "
            "Dispensasi, atau Alfa. Nomor lainnya otomatis dihitung Hadir.",
            color=ft.Colors.GREY_700,
        ),
        (
            ft.Column(list(combined_status_fields.values()), spacing=8)
            if (combined_session or four_fields)
            else ft.Column([
                ft.Row([number_field, status_field, ft.Button("Tambah pengecualian", on_click=add_exception)], wrap=True),
                exception_list,
            ], spacing=6)
        ),
        confirmation,
        ft.Button(
            "Konfirmasi JP ini" if combined_session else "Konfirmasi & simpan absensi",
            on_click=save_attendance,
        ),
    ], spacing=8)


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

    def make_panel(title, controls):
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
        # Root page tetap statis; kolom login di bawah mengelola scroll sendiri.
        page.scroll = None
        page.clean()
        username = field("Username / Kode Guru")
        password = field("Password", password=True)
        full_name = field("Nama lengkap (untuk admin pertama)")
        admin_password = field("Password admin pertama", password=True)
        server_label = ft.Text(
            f"Server: {api.base_url}",
            size=12,
            color=ft.Colors.GREY_700,
            selectable=True,
        )

        def open_server_settings(_):
            url_field = field("Alamat server", api.base_url, width=420)

            def save_server(_):
                if not url_field.value.strip():
                    notify("Alamat server tidak boleh kosong.", True)
                    return
                try:
                    normalized = save_api_url(url_field.value)
                    api.set_base_url(normalized)
                    page.pop_dialog()
                    notify(f"Alamat server disimpan: {normalized}")
                    show_login("Alamat server diperbarui. Silakan login.")
                except Exception as error:
                    notify(str(error), True)

            page.show_dialog(
                ft.AlertDialog(
                    modal=True,
                    title=ft.Text("Alamat server JejakKBM"),
                    content=ft.Column(
                        [
                            ft.Text(
                                "Isi alamat komputer server, misalnya "
                                "http://192.168.1.10:8000. Alamat ini disimpan "
                                "untuk peluncuran berikutnya."
                            ),
                            url_field,
                        ],
                        tight=True,
                        spacing=12,
                    ),
                    actions=[
                        ft.TextButton(
                            "Batal", on_click=lambda _: page.pop_dialog()
                        ),
                        ft.TextButton("Simpan", on_click=save_server),
                    ],
                    actions_alignment=ft.MainAxisAlignment.END,
                )
            )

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
                content=ft.Column(
                    [
                        ft.Container(
                            content=ft.Column(
                                [
                                    ft.Text("JejakKBM", size=36, weight=ft.FontWeight.BOLD),
                                    ft.Text(
                                        "Jurnal Kegiatan Belajar Mengajar Digital",
                                        color=ft.Colors.GREY_700,
                                    ),
                                    server_label,
                                    ft.TextButton(
                                        "Ubah alamat server",
                                        on_click=open_server_settings,
                                    ),
                                    ft.Divider(color=ft.Colors.GREY_200),
                                    ft.Text(
                                        "Masuk ke akun",
                                        size=18,
                                        weight=ft.FontWeight.BOLD,
                                    ),
                                    username,
                                    password,
                                    ft.Text(
                                        "Satu kolom login: akun kelas memakai nama kelas, guru memakai kode guru, dan admin memakai username.",
                                        size=12,
                                        color=ft.Colors.GREY_700,
                                    ),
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
                                    full_name,
                                    admin_password,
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
                        )
                    ],
                    scroll=ft.ScrollMode.AUTO,
                    expand=True,
                    horizontal_alignment=ft.CrossAxisAlignment.CENTER,
                    spacing=0,
                ),
                padding=12,
                expand=True,
            )
        )
        page.update()

    def show_home(user):
        # Dashboard memiliki scroll masing-masing pada sidebar dan panel konten.
        page.scroll = None
        page.clean()
        role = user["role"]
        name = user["full_name"]
        if role == "class_officer":
            # Scroll tetap interaktif; thumb dan track dibuat transparan.
            page.theme.scrollbar_theme = ft.ScrollbarTheme(
                thumb_color=ft.Colors.TRANSPARENT,
                track_color=ft.Colors.TRANSPARENT,
                track_border_color=ft.Colors.TRANSPARENT,
                thickness=6,
            )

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
            sections.append((title, make_panel(title, controls)))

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
            submitted_count = sum(
                status_counts.get(status, 0)
                for status in ("SUBMITTED", "RESUBMITTED", "REVISION_REQUIRED")
            )
            confirmed_count = status_counts.get("APPROVED", 0)
            report_date_value = dashboard.get("report_date", str(date.today()))
            try:
                report_day = date.fromisoformat(str(report_date_value))
            except (TypeError, ValueError):
                report_day = date.today()
            weekday_names = (
                "Senin", "Selasa", "Rabu", "Kamis",
                "Jumat", "Sabtu", "Minggu",
            )
            month_names = (
                "Januari", "Februari", "Maret", "April", "Mei", "Juni",
                "Juli", "Agustus", "September", "Oktober", "November", "Desember",
            )
            formatted_report_date = (
                f"{weekday_names[report_day.weekday()]}, {report_day.day} "
                f"{month_names[report_day.month - 1]} {report_day.year}"
            )
            section("Ringkasan hari ini", [
                ft.Row(
                    [
                        ft.Text(
                            "Pantauan jurnal sekolah",
                            color=ft.Colors.GREY_800,
                            weight=ft.FontWeight.BOLD,
                        ),
                        ft.Text(
                            formatted_report_date,
                            color=ft.Colors.BLUE_700,
                            weight=ft.FontWeight.BOLD,
                        ),
                    ],
                    alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                    vertical_alignment=ft.CrossAxisAlignment.CENTER,
                    width=max((page.width or 1280) - 400, 320),
                    wrap=True,
                ),
                ft.Row(
                    [
                        metric_card("Total kelas", dashboard.get("total_classes", 0)),
                        metric_card("Jurnal terkonfirmasi", confirmed_count),
                        metric_card("Jurnal terkirim", submitted_count),
                    ],
                    wrap=True,
                    width=max((page.width or 1280) - 400, 320),
                    spacing=12,
                ),
            ])

            cutoff_report_area = ft.Column(spacing=5)

            def load_cutoff_report(_=None):
                try:
                    report = api.get(
                        "/reports/daily-cutoff",
                        {"report_date": str(date.today())},
                    )
                    rows = [
                        ft.Text(
                            f"{item['class_name']} • {item['journal_status']}"
                            + (" • TERLAMBAT" if item["is_late"] else ""),
                        )
                        for item in report["classes"]
                    ]
                    cutoff_report_area.controls = [
                        ft.Text(
                            f"Dibuat: {report['generated_at']} WIB • "
                            f"{report['submitted_count']}/{report['total_classes']} terkirim • "
                            f"{report['late_count']} terlambat",
                            weight=ft.FontWeight.BOLD,
                        ),
                        ft.Text(
                            "Belum mengirim: "
                            + (", ".join(report["missing_classes"]) or "Tidak ada")
                        ),
                        *rows,
                    ]
                except Exception as error:
                    cutoff_report_area.controls = [
                        ft.Text(str(error), color=ft.Colors.GREY_700)
                    ]
                page.update()

            users = load_data("/users")
            classes = load_data("/classes")
            teachers = [item for item in users if item["role"] == "teacher"]
            teacher_profiles = {item["user_id"]: item for item in load_data("/teachers")}
            officers = [item for item in users if item["role"] == "class_officer"]
            class_account_names = {}
            for classroom in classes:
                assigned_account = load_data(
                    f"/classes/{classroom['id']}/officer",
                    fallback=None,
                )
                if assigned_account:
                    class_account_names[assigned_account["user_id"]] = classroom["name"]

            directory_area = ft.Column(spacing=12)

            def refresh_account_directory():
                today = date.today()
                duty_rosters = load_data(
                    "/duty-rosters", {"duty_date": str(today)}, fallback=[]
                )
                duty_teacher_ids = {
                    item["teacher_user_id"] for item in duty_rosters
                }
                weekday_names = [
                    "Senin", "Selasa", "Rabu", "Kamis",
                    "Jumat", "Sabtu", "Minggu",
                ]
                day_summary = ft.Text(
                    f"{weekday_names[today.weekday()]}, {today.strftime('%d-%m-%Y')}",
                    weight=ft.FontWeight.BOLD,
                    color=ft.Colors.BLUE_700,
                )

                class_rows = [
                    ft.DataRow(cells=[
                        ft.DataCell(ft.Text(class_account_names.get(
                            item["id"], item["full_name"]
                        ))),
                        ft.DataCell(ft.Text(class_account_names.get(
                            item["id"], item["username"]
                        ))),
                        ft.DataCell(ft.Text(
                            "Aktif" if item["is_active"] else "Nonaktif"
                        )),
                    ])
                    for item in officers
                ]
                teacher_rows = [
                    ft.DataRow(cells=[
                        ft.DataCell(ft.Text(item["full_name"])),
                        ft.DataCell(ft.Text(
                            teacher_profiles.get(item["id"], {}).get("nip")
                            or item["username"]
                        )),
                        ft.DataCell(ft.Text(
                            "Piket" if item["id"] in duty_teacher_ids else "—"
                        )),
                        ft.DataCell(ft.Text(
                            "Aktif" if item["is_active"] else "Nonaktif"
                        )),
                    ])
                    for item in teachers
                ]

                directory_area.controls = [
                    ft.Row([
                        ft.Text(
                            "Daftar akun kelas",
                            weight=ft.FontWeight.BOLD,
                            size=16,
                        ),
                        ft.Container(expand=True),
                        day_summary,
                    ], vertical_alignment=ft.CrossAxisAlignment.CENTER),
                    ft.Row([ft.DataTable(
                        columns=[
                            ft.DataColumn(ft.Text("Nama kelas")),
                            ft.DataColumn(ft.Text("Identitas login")),
                            ft.DataColumn(ft.Text("Status")),
                        ],
                        rows=class_rows,
                        column_spacing=24,
                    )], scroll=ft.ScrollMode.AUTO)
                    if class_rows else ft.Text("Belum ada akun kelas."),
                    ft.Text(
                        "Daftar akun guru",
                        weight=ft.FontWeight.BOLD,
                        size=16,
                    ),
                    ft.Row([ft.DataTable(
                        columns=[
                            ft.DataColumn(ft.Text("Nama guru")),
                            ft.DataColumn(ft.Text("Kode / identitas login")),
                            ft.DataColumn(ft.Text("Piket")),
                            ft.DataColumn(ft.Text("Status")),
                        ],
                        rows=teacher_rows,
                        column_spacing=24,
                    )], scroll=ft.ScrollMode.AUTO)
                    if teacher_rows else ft.Text("Belum ada akun guru."),
                ]
                page.update()

            section("Direktori akun", [
                ft.Text(
                    "Data akun kelas dan guru dipisahkan agar informasi penugasan piket hanya berlaku untuk guru.",
                    color=ft.Colors.GREY_700,
                ),
                directory_area,
            ])

            admin_journals = load_data("/journals")
            draft_journals = [
                item for item in admin_journals if item["status"] == "DRAFT"
            ]
            def correction_journal_label(item):
                class_name = next(
                    (classroom["name"] for classroom in classes if classroom["id"] == item["class_id"]),
                    f"Kelas {item['class_id']}",
                )
                return f"{class_name} • {item['journal_date']}"

            correction_journal_choice = ft.Dropdown(
                label="Pilih jurnal Draft",
                width=responsive_width(360),
                options=[
                    ft.DropdownOption(
                        key=str(item["id"]),
                        text=correction_journal_label(item),
                    )
                    for item in draft_journals
                ],
            )
            correction_area = ft.Column(spacing=10)

            def load_admin_corrections(_=None):
                correction_area.controls.clear()
                try:
                    if not correction_journal_choice.value:
                        raise RuntimeError("Pilih jurnal Draft terlebih dahulu.")
                    journal_id = int(correction_journal_choice.value)
                    sessions = api.get(f"/journals/{journal_id}/sessions")
                    if not sessions:
                        correction_area.controls.append(
                            ft.Text("Belum ada JP yang dapat dikoreksi.")
                        )
                    for session in sessions:
                        jp_label = ", ".join(map(str, session["jp_numbers"]))
                        material_field = field(
                            f"Materi JP {jp_label}",
                            session["material"],
                            multiline=True,
                            width=560,
                        )
                        start_field = field(
                            "Jam mulai tercatat",
                            session["actual_start_time"],
                            width=180,
                        )
                        end_field = field(
                            "Jam selesai tercatat",
                            session["actual_end_time"],
                            width=180,
                        )

                        def save_admin_correction(
                            _, session_id=session["id"],
                            material=material_field,
                            start=start_field,
                            end=end_field,
                        ):
                            try:
                                api.put(f"/journal-sessions/{session_id}", {
                                    "material": material.value.strip(),
                                    "actual_start_time": start.value.strip(),
                                    "actual_end_time": end.value.strip(),
                                })
                                notify(f"Koreksi JP untuk sesi #{session_id} disimpan.")
                                load_admin_corrections()
                            except Exception as error:
                                notify(str(error), True)

                        correction_area.controls.append(
                            ft.Container(
                                content=ft.Column([
                                    ft.Text(
                                        f"JP {jp_label} • {session['subject_name']} • {session['teacher_name']}",
                                        weight=ft.FontWeight.BOLD,
                                    ),
                                    material_field,
                                    ft.Row([start_field, end_field], wrap=True),
                                    button(
                                        f"Simpan koreksi JP #{session['id']}",
                                        save_admin_correction,
                                        True,
                                    ),
                                ], spacing=8),
                                padding=14,
                                bgcolor=ft.Colors.GREY_50,
                                border=ft.Border.all(1, ft.Colors.GREY_200),
                                border_radius=12,
                            )
                        )
                except Exception as error:
                    correction_area.controls = [
                        ft.Text(str(error), color=ft.Colors.GREY_700)
                    ]
                page.update()

            section("Koreksi JP terkunci", [
                ft.Text(
                    "Laporan otomatis pukul 17.00",
                    weight=ft.FontWeight.BOLD,
                ),
                ft.Text(
                    "Snapshot kondisi seluruh kelas dibuat otomatis pada pukul 17.00 WIB. "
                    "Pengiriman setelah cutoff tetap diterima dan ditandai terlambat.",
                    color=ft.Colors.GREY_700,
                ),
                cutoff_report_area,
                ft.Divider(color=ft.Colors.GREY_200),
                ft.Text(
                    "Pengisi pertama tetap mengunci JP. Admin dapat mengoreksi materi/waktu "
                    "selama jurnal masih Draft; seluruh koreksi tercatat di audit log.",
                    color=ft.Colors.GREY_700,
                ),
                correction_journal_choice,
                button("Muat JP terkunci", load_admin_corrections),
                correction_area,
            ])

            def load_teacher_assignment_summary():
                schedules_by_class = {
                    classroom["id"]: load_data(
                        f"/classes/{classroom['id']}/schedule-week",
                        fallback=[],
                    )
                    for classroom in classes
                }
                return summarize_teacher_assignments(
                    [item["id"] for item in teachers],
                    classes,
                    schedules_by_class,
                )

            teacher_assignment_summary = load_teacher_assignment_summary()

            def account_table(records, include_code=False, class_accounts=False):
                columns = [
                    ft.DataColumn(ft.Text("Nama akun")),
                    ft.DataColumn(ft.Text("Nama kelas / login" if class_accounts else "Username internal")),
                ]
                if include_code:
                    columns.extend([
                        ft.DataColumn(ft.Text("Kode guru")),
                        ft.DataColumn(ft.Text("Mapel")),
                        ft.DataColumn(ft.Text("Kelas")),
                        ft.DataColumn(ft.Text("Beban JP/minggu")),
                    ])
                columns.append(ft.DataColumn(ft.Text("Status")))
                rows = []
                for item in records:
                    values = [
                        ft.DataCell(ft.Text(
                            class_account_names.get(item["id"], item["full_name"])
                            if class_accounts else item["full_name"]
                        )),
                        ft.DataCell(ft.Text(
                            class_account_names.get(item["id"], item["username"])
                            if class_accounts else item["username"]
                        )),
                    ]
                    if include_code:
                        profile = teacher_profiles.get(item["id"], {})
                        summary = teacher_assignment_summary.get(item["id"], {})
                        subjects = ", ".join(summary.get("subjects", [])) or "Belum ditugaskan"
                        assigned_classes = ", ".join(summary.get("classes", [])) or "Belum ditugaskan"
                        values.extend([
                            ft.DataCell(ft.Text(profile.get("nip") or "-")),
                            ft.DataCell(ft.Text(subjects)),
                            ft.DataCell(ft.Text(assigned_classes)),
                            ft.DataCell(ft.Text(str(summary.get("jp_count", 0)))),
                        ])
                    values.append(ft.DataCell(ft.Text("Aktif" if item["is_active"] else "Nonaktif")))
                    rows.append(ft.DataRow(cells=values))
                return ft.DataTable(columns=columns, rows=rows, column_spacing=18)

            account_tables = ft.Column([
                ft.Text(f"Akun Kelas ({len(officers)})", weight=ft.FontWeight.BOLD),
                ft.Row([account_table(officers, class_accounts=True)], scroll=ft.ScrollMode.AUTO),
                ft.Text(f"Akun Guru ({len(teachers)})", weight=ft.FontWeight.BOLD),
                ft.Text(
                    "Penugasan diambil dari jadwal mingguan setiap kelas. "
                    "Beban JP adalah jumlah slot pelajaran per minggu, bukan jam aktual.",
                    size=12,
                    color=ft.Colors.GREY_700,
                ),
                ft.Row([account_table(teachers, include_code=True)], scroll=ft.ScrollMode.AUTO),
            ], spacing=8)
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

            section("Akun Admin", [
                new_username, new_name, new_role, new_user_password,
                button("Buat akun admin", create_user, True),
            ])

            teacher_identity = field("Username / Kode Guru")
            teacher_identity.max_length = 30
            teacher_full_name = field("Nama lengkap guru")
            teacher_full_name.max_length = 100
            teacher_password = field("Password awal guru", password=True)
            teacher_password.max_length = 128

            def create_teacher_account(_):
                try:
                    identity = teacher_identity.value.strip()
                    payload = prepare_teacher_account_payload(
                        identity,
                        teacher_full_name.value,
                        identity,
                        teacher_password.value,
                    )
                    result = api.post("/teachers/create-with-account", payload)
                    if not result or not result.get("id") or not result.get("nip"):
                        raise RuntimeError(
                            "Backend memberi respons tidak lengkap. Periksa daftar akun guru "
                            "sebelum mencoba membuat akun dengan username/kode yang sama."
                        )
                    success_message = (
                        f"Akun guru {result['full_name']} berhasil dibuat. "
                        f"Identitas login: {result['nip']}."
                    )
                    teacher_identity.value = ""
                    teacher_full_name.value = ""
                    teacher_password.value = ""
                    show_home(user)
                    notify(success_message)
                except Exception as error:
                    message = str(error)
                    if message.startswith("409:"):
                        message = (
                            "Gagal membuat akun: identitas login sudah dipakai. "
                            "Gunakan identitas yang berbeda. " + message.partition(":")[2].strip()
                        )
                    elif message.startswith("422:"):
                        message = (
                            "Data akun guru tidak sesuai batas input. Periksa kembali username, "
                            "nama, kode guru, dan password. " + message.partition(":")[2].strip()
                        )
                    notify(message, True)

            section("Akun Guru", [
                ft.Text(
                    "Satu identitas dipakai sebagai username sekaligus kode guru untuk login. "
                    "Identitas harus unik (3–30 karakter); nama 2–100 dan password 8–128 karakter."
                ),
                teacher_identity, teacher_full_name, teacher_password,
                button("Buat akun guru", create_teacher_account, True),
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
                teacher_profiles.clear()
                teacher_profiles.update({
                    item["user_id"]: item for item in api.get("/teachers")
                })
                users[:] = account_records
                teachers[:] = [item for item in account_records if item["role"] == "teacher"]
                officers[:] = [item for item in account_records if item["role"] == "class_officer"]
                class_account_names.clear()
                for classroom in classes:
                    assigned_account = load_data(
                        f"/classes/{classroom['id']}/officer",
                        fallback=None,
                    )
                    if assigned_account:
                        class_account_names[assigned_account["user_id"]] = classroom["name"]
                account_to_edit.options = [
                    ft.DropdownOption(
                        key=str(item["id"]),
                        text=f"{class_account_names.get(item['id'], item['full_name']) if item['role'] == 'class_officer' else item['full_name']} • "
                             f"{item['username']} • {item['role']} • "
                             f"{'Aktif' if item['is_active'] else 'Nonaktif'}",
                    )
                    for item in account_records
                ]
                account_to_edit.value = None
                account_edit_name.value = ""
                account_edit_name.disabled = False
                teacher_assignment_summary.clear()
                teacher_assignment_summary.update(load_teacher_assignment_summary())
                refresh_account_directory()
                management_rows = [
                    ft.DataRow(cells=[
                        ft.DataCell(ft.Text(
                            class_account_names.get(item["id"], item["full_name"])
                            if item["role"] == "class_officer" else item["full_name"]
                        )),
                        ft.DataCell(ft.Text(item["username"])),
                        ft.DataCell(ft.Text({
                            "teacher": "Akun Guru",
                            "class_officer": "Akun Kelas",
                            "admin": "Akun Admin",
                        }.get(item["role"], item["role"]))),
                        ft.DataCell(ft.Text("Aktif" if item["is_active"] else "Nonaktif")),
                    ])
                    for item in account_records
                ]
                account_list.controls = [
                    ft.Row([ft.DataTable(
                        columns=[
                            ft.DataColumn(ft.Text("Nama")),
                            ft.DataColumn(ft.Text("Identitas login")),
                            ft.DataColumn(ft.Text("Jenis akun")),
                            ft.DataColumn(ft.Text("Status")),
                        ],
                        rows=management_rows,
                        column_spacing=20,
                    )], scroll=ft.ScrollMode.AUTO)
                ] if management_rows else [ft.Text("Belum ada akun.")]

                page.update()

            def load_account_to_edit(_=None):
                selected = next(
                    (item for item in account_records
                     if str(item["id"]) == account_to_edit.value),
                    None,
                )
                if selected is None:
                    return
                account_edit_name.value = (
                    class_account_names.get(selected["id"], selected["full_name"])
                    if selected["role"] == "class_officer" else selected["full_name"]
                )
                account_edit_name.disabled = selected["role"] == "class_officer"
                account_new_password.value = ""
                page.update()

            account_to_edit.on_change = load_account_to_edit

            def update_account_name(_):
                try:
                    if not account_to_edit.value:
                        raise RuntimeError("Pilih akun yang akan diubah.")
                    selected = next(
                        (item for item in account_records if str(item["id"]) == account_to_edit.value),
                        None,
                    )
                    if selected is None:
                        raise RuntimeError("Akun yang dipilih tidak ditemukan.")
                    if selected["role"] == "class_officer":
                        raise RuntimeError("Nama akun kelas mengikuti nama kelas dan tidak diubah dari menu ini.")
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

            def delete_account(_):
                try:
                    if not account_to_edit.value:
                        raise RuntimeError("Pilih akun yang akan dihapus.")
                    selected = next(
                        (item for item in account_records
                         if str(item["id"]) == account_to_edit.value),
                        None,
                    )
                    if selected is None:
                        raise RuntimeError("Akun yang dipilih tidak ditemukan.")
                    if selected["id"] == user["id"]:
                        raise RuntimeError("Akun yang sedang digunakan tidak dapat dihapus.")

                    def confirm_delete(_):
                        page.pop_dialog()
                        try:
                            api.request("DELETE", f"/users/{selected['id']}")
                            notify(f"Akun {selected['full_name']} berhasil dihapus.")
                            refresh_account_list()
                        except Exception as error:
                            notify(str(error), True)

                    dialog = ft.AlertDialog(
                        modal=True,
                        title=ft.Text("Hapus akun secara permanen?"),
                        content=ft.Text(
                            f"Akun {class_account_names.get(selected['id'], selected['full_name']) if selected['role'] == 'class_officer' else selected['full_name']} ({selected['username']}) "
                            "akan dihapus dari database. Tindakan ini tidak dapat dibatalkan. "
                            "Akun yang memiliki riwayat jurnal atau absensi akan ditolak "
                            "agar data historis tetap utuh."
                        ),
                        actions=[
                            ft.TextButton(
                                "Batal",
                                on_click=lambda _: page.pop_dialog(),
                            ),
                            ft.TextButton(
                                "Hapus permanen",
                                on_click=confirm_delete,
                            ),
                        ],
                        actions_alignment=ft.MainAxisAlignment.END,
                    )
                    page.show_dialog(dialog)
                except Exception as error:
                    notify(str(error), True)

            section("Pengelolaan akun", [
                ft.Text(
                    "Ubah nama, atur ulang password, atau hapus akun yang tidak lagi digunakan."
                ),
                button("Muat ulang daftar akun", refresh_account_list),
                account_list,
                account_to_edit,
                account_edit_name,
                button("Simpan nama", update_account_name, True),
                account_new_password,
                button("Atur ulang password", reset_account_password),
                button("Hapus akun", delete_account),
                ft.Text(
                    "Penghapusan bersifat permanen. Akun dengan riwayat jurnal/absensi "
                    "tidak dapat dihapus; akun admin aktif terakhir dan akun yang sedang "
                    "digunakan juga dilindungi.",
                    color=ft.Colors.GREY_700,
                ),
            ])
            refresh_account_list()

            class_name = field("Nama kelas")
            academic_year = field("Tahun ajaran", "2026/2027")
            class_password = field("Password akun kelas (minimal 8 karakter)", password=True)
            roster_size = field("Jumlah nomor absen siswa", "40")

            def create_class(_):
                try:
                    if len(class_password.value) < 8:
                        raise RuntimeError("Password akun kelas minimal 8 karakter.")
                    if not roster_size.value.isdigit() or not 1 <= int(roster_size.value) <= 60:
                        raise RuntimeError("Jumlah nomor absen harus antara 1 sampai 60.")
                    result = api.post("/classes/create-with-officer", {
                        "name": class_name.value.strip(),
                        "academic_year": academic_year.value.strip(),
                        "officer_password": class_password.value,
                        "roster_size": int(roster_size.value),
                    })
                    notify(
                        f"Kelas berhasil dibuat. Login akun kelas menggunakan nama "
                        f"'{result['classroom']['name']}' dan password yang telah ditentukan."
                    )
                    show_home(user)
                except Exception as error:
                    notify(str(error), True)

            class_table = ft.DataTable(
                columns=[
                    ft.DataColumn(ft.Text("Nama kelas")),
                    ft.DataColumn(ft.Text("Tahun ajaran")),
                ],
                rows=[
                    ft.DataRow(cells=[
                        ft.DataCell(ft.Text(c["name"])),
                        ft.DataCell(ft.Text(c["academic_year"])),
                    ])
                    for c in classes
                ],
            )
            section("Akun Kelas", [
                ft.Text("Contoh penamaan: X TPM 10, XI RPL 2, atau XII TKJ 1. Nama kelas menjadi identitas login akun kelas."),
                ft.Text("Satu kali simpan akan membuat kelas, akun kelas, dan daftar nomor absen."),
                class_name, academic_year, class_password, roster_size,
                button("Buat kelas dan akun kelas", create_class, True),
            ])
            subject_name = field("Nama mapel")
            subject_edit_choice = ft.Dropdown(
                label="Pilih mapel untuk diubah", width=responsive_width(320), options=[],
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

            section("Mapel", [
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

            section("Rekap Absensi", [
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

            section("Rekap KBM", [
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
            week_class_identity = ft.Text(
                "Belum ada kelas dipilih.", weight=ft.FontWeight.BOLD,
                color=ft.Colors.BLUE_800,
            )
            week_draft = []
            selected_week_key = {"value": None}
            week_dirty = {"value": False}
            loaded_week_class = {"value": None}
            week_class_cache = {}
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
            editor_jp = ft.Dropdown(
                label="Nomor JP", width=responsive_width(180), value="2",
                options=[
                    ft.DropdownOption(key=str(jp), text=f"JP {jp}")
                    for jp in available_schedule_jp_numbers("Monday")
                ],
            )
            editor_time_preview = ft.Text(
                "Waktu: 07:45–08:30", color=ft.Colors.GREY_700, size=13
            )
            editor_type = ft.Dropdown(
                label="Jenis kegiatan", width=responsive_width(260), value="LESSON",
                options=[
                    ft.DropdownOption(key="LESSON", text="Pelajaran"),
                    ft.DropdownOption(key="FREE", text="Kosong"),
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
                ft.Row([editor_jp, editor_time_preview], wrap=True),
                editor_type,
                editor_subject,
                editor_teacher,
            ], spacing=10)

            def week_key(slot):
                return slot.get("_draft_key") or f"slot-{slot['id']}"

            def render_week_grid():
                week_grid.controls.clear()
                for day in week_days:
                    day_slots = [
                        slot for slot in week_draft if slot["day_of_week"] == day
                        and not (
                            (day == "Monday" and slot.get("jp_number") == 1)
                            or (day == "Friday" and slot.get("jp_number") in (1, 2))
                        )
                    ]
                    fixed_slots = [
                        {
                            "_fixed_display": True, "slot_order": 0,
                            "jp_number": 1, "start_time": "07:00", "end_time": "07:45",
                            "slot_type": "ASSEMBLY", "title": "Apel",
                        }
                    ] if day == "Monday" else []
                    if day == "Friday":
                        fixed_slots.extend([
                            {
                                "_fixed_display": True, "slot_order": 0,
                                "jp_number": 1, "start_time": "07:00", "end_time": "07:45",
                                "slot_type": "COCURRICULAR", "title": "Kokurikuler JP 1",
                            },
                            {
                                "_fixed_display": True, "slot_order": 0,
                                "jp_number": 2, "start_time": "07:45", "end_time": "08:30",
                                "slot_type": "COCURRICULAR", "title": "Kokurikuler JP 2",
                            },
                        ])
                    fixed_slots.extend([
                        {
                            "_fixed_display": True, "slot_order": 0, "jp_number": None,
                            "start_time": start, "end_time": end,
                            "slot_type": "BREAK", "title": "Istirahat",
                        }
                        for start, end in FIXED_BREAKS
                    ])
                    display_slots = sorted(
                        [*day_slots, *fixed_slots],
                        key=lambda slot: (slot["start_time"], slot["end_time"]),
                    )
                    cards = []
                    for slot in display_slots:
                        description = (
                            slot.get("title")
                            or (f"JP {slot['jp_number']}" if slot.get("jp_number")
                                else slot["slot_type"].replace("_", " ").title())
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
                        if slot.get("_fixed_display"):
                            cards.append(ft.Container(
                                content=ft.Text(label, size=12, color=ft.Colors.GREY_700),
                                width=190, padding=10,
                                bgcolor=ft.Colors.GREY_100,
                                border=ft.Border.all(1, ft.Colors.GREY_300),
                                border_radius=8,
                            ))
                            continue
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
                configure_editor_jp_options(selected.get("jp_number"))
                selected_jp = selected.get("jp_number")
                editor_jp.value = str(selected_jp) if selected_jp is not None else ""
                if selected_jp is None:
                    editor_time_preview.value = "Pilih nomor JP untuk menentukan waktu."
                else:
                    start_time, end_time = SCHOOL_JP_TIMES[selected_jp]
                    editor_time_preview.value = f"Waktu: {start_time}–{end_time}"
                editor_type.value = (
                    "SCHOOL_ACTIVITY"
                    if selected["slot_type"] in ("ASSEMBLY", "COCURRICULAR")
                    else "FREE" if selected["slot_type"] == "SPECIAL_EVENT"
                    else selected["slot_type"]
                )
                editor_subject.value = (
                    str(selected["subject_id"]) if selected.get("subject_id") else ""
                )
                editor_teacher.value = (
                    str(selected["teacher_id"]) if selected.get("teacher_id") else ""
                )
                update_week_editor_type()
                render_week_grid()

            def configure_editor_jp_options(preferred_jp=None):
                selected_key = selected_week_key["value"]
                occupied = {
                    slot["jp_number"] for slot in week_draft
                    if slot["day_of_week"] == editor_day.value
                    and slot.get("jp_number") is not None
                    and week_key(slot) != selected_key
                }
                available = [
                    jp for jp in available_schedule_jp_numbers(editor_day.value)
                    if jp not in occupied
                ]
                editor_jp.options = [
                    ft.DropdownOption(key=str(jp), text=f"JP {jp}")
                    for jp in available
                ]
                current = str(preferred_jp) if preferred_jp is not None else editor_jp.value
                if current not in {str(jp) for jp in available}:
                    current = str(available[0]) if available else None
                editor_jp.value = current
                if current is not None:
                    start_time, end_time = SCHOOL_JP_TIMES[int(current)]
                    editor_time_preview.value = f"Waktu: {start_time}–{end_time}"
                else:
                    editor_time_preview.value = "Tidak ada JP reguler tersisa."
                page.update()

            def update_editor_day(_=None):
                configure_editor_jp_options()

            editor_day.on_change = update_editor_day
            editor_jp.on_change = lambda _: configure_editor_jp_options(editor_jp.value)

            def update_week_editor_type(_=None):
                is_lesson = editor_type.value == "LESSON"
                editor_subject.disabled = not is_lesson
                editor_teacher.disabled = not is_lesson
                if not is_lesson:
                    editor_subject.value = ""
                    editor_teacher.value = ""
                page.update()

            editor_type.on_change = update_week_editor_type

            def _class_record(class_id):
                return next(
                    item for item in classes if item["id"] == int(class_id)
                )

            def _set_week_class_identity(class_id):
                selected_class = _class_record(class_id)
                week_class_identity.value = (
                    f"Jadwal khusus kelas {selected_class['name']} "
                    f"({selected_class['academic_year']})"
                )

            def _cache_active_week_class():
                class_id = loaded_week_class["value"]
                if class_id is None:
                    return
                week_class_cache[class_id] = {
                    "slots": [dict(slot) for slot in week_draft],
                    "dirty": week_dirty["value"],
                    "selected_key": selected_week_key["value"],
                }

            def _load_week_class_from_server(class_id):
                result = api.get(f"/classes/{int(class_id)}/schedule-week")
                slots = []
                for slot in result:
                    is_fixed_slot = (
                        slot["slot_type"] in {"ASSEMBLY", "COCURRICULAR", "BREAK"}
                        or (slot["day_of_week"] == "Monday" and slot.get("jp_number") == 1)
                        or (slot["day_of_week"] == "Friday" and slot.get("jp_number") in (1, 2))
                    )
                    if is_fixed_slot:
                        continue
                    item = dict(slot)
                    item["_draft_key"] = f"slot-{slot['id']}"
                    slots.append(item)
                return slots

            def load_week_schedule(event=None):
                # Flet event carries the newly selected key; read it directly instead
                # of relying on a possibly stale Dropdown.value during on_change.
                event_control = getattr(event, "control", None)
                event_value = getattr(event_control, "value", None)
                selected_value = event_value if event_control is week_class else week_class.value
                requested_class = str(selected_value) if selected_value else None
                current_class = loaded_week_class["value"]
                if requested_class is None:
                    _cache_active_week_class()
                    week_draft.clear()
                    loaded_week_class["value"] = None
                    selected_week_key["value"] = None
                    week_dirty["value"] = False
                    week_class_identity.value = "Belum ada kelas dipilih."
                    render_week_grid()
                    return

                try:
                    if requested_class != current_class:
                        # Simpan draft kelas sebelumnya dalam memori, lalu pindah langsung.
                        _cache_active_week_class()
                        cached = week_class_cache.get(requested_class)
                        if cached is None:
                            slots = _load_week_class_from_server(requested_class)
                            dirty = False
                            selected_key = None
                        else:
                            slots = [dict(slot) for slot in cached["slots"]]
                            dirty = cached["dirty"]
                            selected_key = cached["selected_key"]
                        week_draft.clear()
                        week_draft.extend(slots)
                        loaded_week_class["value"] = requested_class
                        week_dirty["value"] = dirty
                        selected_week_key["value"] = selected_key
                        _set_week_class_identity(requested_class)
                        render_week_grid()
                        if selected_key is not None:
                            select_week_slot(selected_key)
                        page.update()
                        return

                    # Tombol muat ulang hanya menyegarkan kelas yang sama.
                    if week_dirty["value"]:
                        notify(
                            "Draft kelas ini belum disimpan. Simpan dulu sebelum memuat ulang dari database.",
                            True,
                        )
                        return
                    slots = _load_week_class_from_server(requested_class)
                    week_draft.clear()
                    week_draft.extend(slots)
                    selected_week_key["value"] = None
                    loaded_week_class["value"] = requested_class
                    week_dirty["value"] = False
                    week_class_cache.pop(requested_class, None)
                    _set_week_class_identity(requested_class)
                    render_week_grid()
                    page.update()
                except Exception as error:
                    notify(f"Gagal memuat jadwal kelas: {error}", True)

            def add_week_slot(_):
                if not week_class.value:
                    notify("Pilih kelas terlebih dahulu.", True)
                    return
                day = editor_day.value
                same_day = [slot for slot in week_draft if slot["day_of_week"] == day]
                try:
                    suggestion = suggest_next_schedule_values(same_day, day)
                except ValueError as error:
                    notify(str(error), True)
                    return
                new_week_key["value"] += 1
                editor_day.value = day
                configure_editor_jp_options(suggestion["jp_number"])
                item = {
                    "id": None,
                    "_draft_key": f"new-{new_week_key['value']}",
                    "day_of_week": day,
                    "slot_order": suggestion["jp_number"],
                    "jp_number": suggestion["jp_number"],
                    "start_time": suggestion["start_time"],
                    "end_time": suggestion["end_time"],
                    "slot_type": "LESSON",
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
                    if not editor_jp.value:
                        raise ValueError("Pilih nomor JP.")
                    jp_number = int(editor_jp.value)
                    start_time, end_time = SCHOOL_JP_TIMES[jp_number]
                    selected.update({
                        "day_of_week": editor_day.value,
                        "slot_order": jp_number,
                        "jp_number": jp_number,
                        "start_time": start_time,
                        "end_time": end_time,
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
                try:
                    suggestion = suggest_next_schedule_values(same_day, target_day)
                except ValueError as error:
                    notify(str(error), True)
                    return
                new_week_key["value"] += 1
                copied = dict(source)
                copied.update({
                    "id": None,
                    "_draft_key": f"new-{new_week_key['value']}",
                    "day_of_week": target_day,
                    "slot_order": suggestion["jp_number"],
                    "jp_number": suggestion["jp_number"],
                    "start_time": suggestion["start_time"],
                    "end_time": suggestion["end_time"],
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
                    target_jps = available_schedule_jp_numbers(target_day)
                    if len(clones) >= len(target_jps):
                        notify(
                            f"Jadwal {week_day_names[source_day]} memiliki lebih banyak slot "
                            f"daripada JP yang tersedia pada {week_day_names[target_day]}.",
                            True,
                        )
                        return
                    target_jp = target_jps[len(clones)]
                    target_start, target_end = SCHOOL_JP_TIMES[target_jp]
                    clone.update({
                        "id": None,
                        "_draft_key": f"new-{new_week_key['value']}",
                        "day_of_week": target_day,
                        "slot_order": target_jp,
                        "jp_number": target_jp,
                        "start_time": target_start,
                        "end_time": target_end,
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
                    archived_count = int(result.get("archived_slots", 0))
                    notify(
                        f"Jadwal tersimpan: {result['saved_slots']} slot, "
                        f"{result['deleted_slots']} slot dihapus."
                        + (
                            f" {archived_count} slot lama diarsipkan karena "
                            "sudah dipakai jurnal."
                            if archived_count else ""
                        )
                    )
                    week_dirty["value"] = False
                    week_class_cache.pop(str(week_class.value), None)
                    load_week_schedule()
                except Exception as error:
                    notify(str(error), True)
                finally:
                    save_week_button.disabled = False
                    page.update()

            week_class.on_change = load_week_schedule
            if week_class.value:
                load_week_schedule()
            save_week_button = button("Simpan jadwal semester", save_week_schedule, True)
            section("Jadwal semester", [
                ft.Text(
                    "Setiap kelas memiliki jadwal sendiri. Perubahan hanya berlaku untuk kelas "
                    "yang sedang dipilih, tidak mengubah jadwal kelas lain."
                ),
                ft.Text(
                    "Apel Senin, Kokurikuler Jumat, dan dua waktu istirahat ditampilkan "
                    "sebagai slot tetap sistem. Tidak perlu menambahkannya di editor.",
                    size=12, color=ft.Colors.GREY_700,
                ),
                ft.Row([
                    button("Muat ulang jadwal kelas terpilih", load_week_schedule),
                    week_class,
                ], wrap=True, vertical_alignment=ft.CrossAxisAlignment.CENTER),
                week_grid,
                ft.Divider(color=ft.Colors.GREY_200),
                ft.Text("Editor slot terpilih", weight=ft.FontWeight.BOLD),
                editor_fields,
                ft.Row([
                    button("Tambah slot", add_week_slot),
                    button("Terapkan perubahan", apply_week_slot, True),
                    button("Hapus slot", remove_week_slot),
                    save_week_button,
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
            officer_state = {"classroom": None, "journal": None, "schedule": None,
                             "sessions": [], "roster": [], "selected_slot": None}
            journal_workspace = ft.Column(spacing=12)
            jp_workspace = ft.Column(spacing=12)
            jp_material_field = field("Materi pembelajaran", multiline=True, width=600)
            jp_attendance_panel = ft.Column(spacing=8)

            def officer_assignment_for_date(selected_date):
                assigned = []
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
                        assigned.append(classroom)
                if not assigned:
                    raise RuntimeError(
                        "Tidak ada kelas yang ditugaskan kepada akun ini pada tanggal tersebut."
                    )
                if len(assigned) > 1:
                    raise RuntimeError(
                        "Akun ini memiliki lebih dari satu penugasan kelas aktif. "
                        "Periksa penugasan Akun Kelas di Admin."
                    )
                return assigned[0]

            def refresh_officer_journal(_=None):
                try:
                    selected_date = str(date.today())
                    classroom = officer_assignment_for_date(selected_date)
                    journal = api.post("/journals", {
                        "class_id": classroom["id"],
                        "journal_date": selected_date,
                        "officer_user_id": user["id"],
                    })
                    journal = api.get(f"/journals/{journal['id']}")
                    schedule = api.get(
                        f"/classes/{classroom['id']}/daily-schedule",
                        {"on_date": selected_date},
                    )
                    sessions = api.get(f"/journals/{journal['id']}/sessions")
                    roster = api.get(f"/classes/{classroom['id']}/roster")
                    officer_state.update({
                        "classroom": classroom, "journal": journal,
                        "schedule": schedule, "sessions": sessions, "roster": roster,
                    })
                    render_officer_journal_workspace()
                except Exception as error:
                    journal_workspace.controls = [
                        ft.Text(f"Gagal memuat ruang jurnal: {error}", color=ft.Colors.RED_700)
                    ]
                    notify(str(error), True)
                    page.update()

            def render_officer_journal_workspace():
                journal_workspace.controls.clear()
                classroom = officer_state["classroom"]
                journal = officer_state["journal"]
                schedule = officer_state["schedule"]
                sessions = officer_state["sessions"]
                roster = officer_state["roster"]
                if not all((classroom, journal, schedule)):
                    journal_workspace.controls.append(
                        ft.Text("Jadwal dan jurnal hari ini belum dapat dimuat.")
                    )
                    page.update()
                    return

                session_by_slot = {
                    slot_id: session
                    for session in sessions
                    for slot_id in session["slot_ids"]
                }
                active_roster_count = sum(
                    1 for item in roster if item.get("is_active", True)
                )
                ordered_slots = sorted(
                    schedule.get("slots", []),
                    key=lambda item: (
                        item.get("start_time") or "99:99",
                        item.get("end_time") or "99:99",
                    ),
                )
                lesson_count = sum(
                    1 for item in ordered_slots
                    if item.get("slot_type") == "LESSON"
                    and item.get("jp_number") is not None
                )
                complete_count = 0
                rows = []

                for slot in ordered_slots:
                    is_lesson = (
                        slot.get("slot_type") == "LESSON"
                        and slot.get("jp_number") is not None
                    )
                    session = session_by_slot.get(slot.get("slot_id")) if is_lesson else None
                    records = []
                    if session:
                        try:
                            records = api.get(
                                f"/journal-sessions/{session['id']}/class-attendance"
                            )
                            records = [
                                item for item in records
                                if item["slot_id"] == slot["slot_id"]
                            ]
                        except Exception:
                            records = []
                    material_done = bool(
                        session and (session.get("material") or "").strip()
                    )
                    attendance_done = (
                        active_roster_count > 0
                        and len(records) == active_roster_count
                    )
                    complete = material_done and attendance_done
                    if complete:
                        complete_count += 1

                    if is_lesson:
                        subject = slot.get("subject_name") or (
                            session.get("subject_name") if session else "Mapel belum diatur"
                        )
                        teacher = (
                            slot.get("actual_teacher_name")
                            or slot.get("scheduled_teacher_name")
                            or (session.get("teacher_name") if session else None)
                            or "Guru belum diatur"
                        )
                        attendance_text = (
                            f"{len(records)}/{active_roster_count} siswa"
                            if active_roster_count else "Roster belum tersedia"
                        )
                        status = (
                            f"LENGKAP ({attendance_text})" if complete else
                            f"Materi tersimpan | Absensi {attendance_text}"
                            if material_done else
                            f"Materi belum diisi | Absensi {attendance_text}"
                        )
                        row = ft.DataRow(
                            on_select_change=(
                                lambda _, selected_id=slot["slot_id"]:
                                    open_officer_jp_workspace(selected_id)
                            ),
                            cells=[
                                ft.DataCell(ft.Text(
                                    f"{slot.get('start_time', '-')} - {slot.get('end_time', '-')}"
                                )),
                                ft.DataCell(ft.Text(
                                    f"JP {slot['jp_number']}",
                                    weight=ft.FontWeight.BOLD,
                                )),
                                ft.DataCell(ft.Text(subject)),
                                ft.DataCell(ft.Text(teacher)),
                                ft.DataCell(ft.Text(status)),
                                ft.DataCell(ft.Text("Buka JP", color=ft.Colors.BLUE_700)),
                            ],
                        )
                    else:
                        activity = (
                            slot.get("activity_name")
                            or slot.get("subject_name")
                            or slot.get("label")
                            or slot.get("slot_type", "Kegiatan")
                        )
                        row = ft.DataRow(
                            cells=[
                                ft.DataCell(ft.Text(
                                    f"{slot.get('start_time', '-')} - {slot.get('end_time', '-')}"
                                )),
                                ft.DataCell(ft.Text("-")),
                                ft.DataCell(ft.Text(str(activity))),
                                ft.DataCell(ft.Text("-")),
                                ft.DataCell(ft.Text("Agenda")),
                                ft.DataCell(ft.Text("")),
                            ],
                        )
                    rows.append(row)

                journal_workspace.controls.extend([
                    ft.Row([
                        ft.Column([
                            ft.Text(classroom["name"], size=22, weight=ft.FontWeight.BOLD),
                            ft.Text(
                                f"Jadwal hari ini | {journal['journal_date']}",
                                color=ft.Colors.GREY_700,
                            ),
                        ], spacing=2),
                        ft.Container(expand=True),
                        ft.Chip(label=ft.Text(journal["status"])),
                    ]),
                    ft.Text(
                        "Jadwal diurutkan berdasarkan jam. Klik baris JP untuk membuka "
                        "materi dan absensi. Kegiatan selain pelajaran tetap ditampilkan "
                        "agar siswa dapat melihat agenda satu hari penuh.",
                        color=ft.Colors.GREY_700,
                    ),
                    ft.Row([
                        metric_card("JP pelajaran", lesson_count),
                        metric_card("JP lengkap", complete_count),
                    ], wrap=True, spacing=10),
                    button("Muat ulang jadwal dan status", refresh_officer_journal),
                ])
                if officer_state.get("selected_slot") is not None:
                    journal_workspace.controls.extend([
                        button("Kembali ke jadwal", lambda _: close_officer_jp_workspace()),
                        ft.Divider(),
                        jp_workspace,
                    ])
                elif rows:
                    journal_workspace.controls.append(
                        ft.DataTable(
                                columns=[
                                    ft.DataColumn(ft.Text("Waktu")),
                                    ft.DataColumn(ft.Text("JP")),
                                    ft.DataColumn(ft.Text("Mata pelajaran / kegiatan")),
                                    ft.DataColumn(ft.Text("Guru")),
                                    ft.DataColumn(ft.Text("Kelengkapan")),
                                    ft.DataColumn(ft.Text("Aksi")),
                                ],
                                rows=rows,
                                column_spacing=10,
                                data_row_min_height=44,
                                heading_row_height=42,
                            )
                    )
                else:
                    journal_workspace.controls.append(
                        ft.Text("Belum ada jadwal untuk kelas ini pada hari ini.")
                    )

                if journal["status"] == "DRAFT":
                    journal_workspace.controls.extend([
                        button("Kirim jurnal harian", confirm_submit_class_journal, True),
                        ft.Text(
                            "Kirim setelah seluruh materi dan absensi diverifikasi "
                            "bersama guru pengajar.",
                            size=12, color=ft.Colors.GREY_700,
                        ),
                    ])
                elif journal["status"] == "REVISION_REQUIRED":
                    journal_workspace.controls.append(
                        button("Mulai perbaikan jurnal", start_officer_revision, True)
                    )
                else:
                    journal_workspace.controls.append(
                        ft.Text("Jurnal sudah dikirim dan menunggu pemeriksaan guru piket.")
                    )
                page.update()

            def open_officer_jp_workspace(slot_id):
                officer_state["selected_slot"] = slot_id
                render_officer_jp_workspace()
                render_officer_journal_workspace()

            def close_officer_jp_workspace():
                officer_state["selected_slot"] = None
                jp_workspace.controls.clear()
                render_officer_journal_workspace()

            def render_officer_jp_workspace():
                jp_workspace.controls.clear()
                jp_attendance_panel.controls.clear()
                slot_id = officer_state.get("selected_slot")
                schedule = officer_state.get("schedule")
                journal = officer_state.get("journal")
                if not slot_id or not schedule or not journal:
                    jp_workspace.controls.append(
                        ft.Text("Pilih tombol Lihat / isi JP dari halaman Ruang Kerja Jurnal.")
                    )
                    page.update()
                    return
                slot = next(
                    (item for item in schedule["slots"] if item["slot_id"] == slot_id),
                    None,
                )
                if slot is None:
                    jp_workspace.controls.append(ft.Text("JP tidak ditemukan pada jadwal."))
                    page.update()
                    return
                session = next(
                    (item for item in officer_state["sessions"]
                     if slot_id in item["slot_ids"]),
                    None,
                )
                teacher_name = (
                    slot.get("scheduled_teacher_name")
                    or (session.get("teacher_name") if session else None)
                    or "Guru belum diatur"
                )
                subject_name = slot.get("subject_name") or (
                    session.get("subject_name") if session else "Mapel belum diatur"
                )
                jp_workspace.controls.extend([
                    button("Tutup detail JP", lambda _: close_officer_jp_workspace()),
                    ft.Text(
                        f"{officer_state['classroom']['name']} - JP {slot['jp_number']}",
                        size=20, weight=ft.FontWeight.BOLD,
                    ),
                    ft.Text(
                        f"{subject_name} - {teacher_name} - "
                        f"{slot['start_time']} - {slot['end_time']}",
                        color=ft.Colors.GREY_700,
                    ),
                    ft.Divider(),
                ])
                if journal["status"] != "DRAFT":
                    jp_workspace.controls.append(
                        ft.Text("Jurnal sudah dikirim. JP ini hanya dapat dilihat.")
                    )
                elif session is None:
                    jp_material_field.value = ""
                    jp_material_field.disabled = False

                    def save_officer_jp_material(_):
                        try:
                            material_value = (jp_material_field.value or "").strip()
                            if not material_value:
                                raise RuntimeError("Materi pembelajaran wajib diisi.")
                            result = api.post(
                                f"/journals/{journal['id']}/class-sessions/batch",
                                {"entries": [{
                                    "slot_id": slot_id,
                                    "material": material_value,
                                    "actual_start_time": slot["start_time"],
                                    "actual_end_time": slot["end_time"],
                                }]},
                            )
                            if not result:
                                raise RuntimeError("Server tidak mengembalikan sesi yang tersimpan.")
                            notify(f"Materi JP {slot['jp_number']} berhasil disimpan.")
                            refresh_officer_journal()
                            render_officer_jp_workspace()
                        except Exception as error:
                            notify(str(error), True)
                    jp_workspace.controls.extend([
                        ft.Text("Materi pembelajaran", weight=ft.FontWeight.BOLD),
                        jp_material_field,
                        button("Simpan materi pembelajaran",
                               save_officer_jp_material, True),
                    ])
                else:
                    jp_workspace.controls.extend([
                        ft.Text("Materi pembelajaran", weight=ft.FontWeight.BOLD),
                        ft.Container(
                            content=ft.Text(session.get("material") or "Materi belum dicatat."),
                            padding=12,
                            bgcolor=ft.Colors.GREY_50,
                            border_radius=8,
                        ),
                        ft.Text(
                            f"Materi dicatat oleh: {session.get('teacher_name') or teacher_name}. "
                            "Isian dikunci oleh pengisi pertama.",
                            size=12, color=ft.Colors.GREY_700,
                        ),
                    ])

                if session:
                    try:
                        roster = officer_state["roster"]
                        records = api.get(
                            f"/journal-sessions/{session['id']}/class-attendance"
                        )
                        records = [
                            item for item in records if item["slot_id"] == slot_id
                        ]
                        jp_attendance_panel.controls = [build_exception_attendance_form(
                            api, page, notify, session["id"], slot_id,
                            session["teacher_id"], roster, records,
                            lambda: refresh_and_render_officer_jp(),
                            responsive_width(320),
                            four_fields=True,
                        )]
                    except Exception as error:
                        jp_attendance_panel.controls = [
                            ft.Text(f"Gagal memuat absensi JP: {error}",
                                    color=ft.Colors.RED_700)
                        ]
                    jp_workspace.controls.extend([
                        ft.Divider(),
                        ft.Text("Absensi kelas", weight=ft.FontWeight.BOLD),
                        ft.Text(
                            f"Jumlah siswa aktif: {sum(1 for item in officer_state['roster'] if item.get('is_active', True))}",
                            color=ft.Colors.GREY_700,
                        ),
                        jp_attendance_panel,
                    ])
                else:
                    jp_workspace.controls.append(
                        ft.Text("Absensi akan tersedia setelah materi JP tersimpan.",
                                color=ft.Colors.GREY_700)
                    )
                page.update()

            def refresh_and_render_officer_jp():
                refresh_officer_journal()
                render_officer_jp_workspace()

            def confirm_submit_class_journal(_):
                dialog = ft.AlertDialog(
                    modal=True,
                    title=ft.Text("Konfirmasi sebelum mengirim jurnal"),
                    content=ft.Text(
                        "Apakah Anda sudah mengonfirmasi materi dan absensi setiap JP "
                        "bersama guru yang mengajar? Pastikan data sesuai. Jika sudah, "
                        "lanjutkan; sistem tetap akan memeriksa kelengkapan materi dan absensi."
                    ),
                    actions=[
                        ft.TextButton("Belum", on_click=lambda _: page.pop_dialog()),
                        ft.TextButton(
                            "Ya, sudah dikonfirmasi",
                            on_click=submit_class_journal_confirmed,
                        ),
                    ],
                )
                page.show_dialog(dialog)

            def submit_class_journal_confirmed(_):
                page.pop_dialog()
                try:
                    journal = officer_state["journal"]
                    schedule = officer_state["schedule"] or {}
                    sessions = officer_state["sessions"]
                    roster = officer_state["roster"]
                    active_roster_count = sum(
                        1 for item in roster if item.get("is_active", True)
                    )
                    session_by_slot = {
                        slot_id: session
                        for session in sessions
                        for slot_id in session["slot_ids"]
                    }
                    incomplete = []
                    for slot in schedule.get("slots", []):
                        if slot.get("slot_type") != "LESSON" or slot.get("jp_number") is None:
                            continue
                        session = session_by_slot.get(slot.get("slot_id"))
                        material_done = bool(
                            session and (session.get("material") or "").strip()
                        )
                        attendance_done = False
                        if session and active_roster_count:
                            try:
                                records = api.get(
                                    f"/journal-sessions/{session['id']}/class-attendance"
                                )
                                attendance_done = sum(
                                    1 for item in records
                                    if item.get("slot_id") == slot.get("slot_id")
                                ) == active_roster_count
                            except Exception:
                                attendance_done = False
                        if not (material_done and attendance_done):
                            missing_parts = []
                            if not material_done:
                                missing_parts.append("materi")
                            if not attendance_done:
                                missing_parts.append("absensi")
                            incomplete.append(
                                f"JP {slot.get('jp_number', '-')}: " + " + ".join(missing_parts)
                            )
                    if incomplete:
                        notify(
                            "Jurnal belum terisi semua. Setiap JP wajib memiliki materi "
                            "dan absensi lengkap. Periksa " + "; ".join(incomplete) + ".",
                            True,
                        )
                        return

                    api.post(
                        f"/journals/{journal['id']}/submit",
                        {"officer_user_id": user["id"]},
                    )
                    notify("Jurnal berhasil dikirim ke antrean pemeriksaan guru piket.")
                    refresh_officer_journal()
                    render_officer_journal_workspace()
                except Exception as error:
                    notify(str(error), True)

            def start_officer_revision(_):
                try:
                    journal = officer_state["journal"]
                    api.post(
                        f"/journals/{journal['id']}/revision/start",
                        {"officer_user_id": user["id"]},
                    )
                    notify("Mode perbaikan jurnal dibuka.")
                    refresh_officer_journal()
                except Exception as error:
                    notify(str(error), True)

            section("Jadwal & jurnal hari ini", [journal_workspace])
            refresh_officer_journal()
            notifications = load_data("/notifications", {"user_id": user["id"]})
        elif role == "teacher":
            current_schedule_area = ft.Column(spacing=6)
            current_slot_data = {"slot": None}
            quick_material = field("Materi pembelajaran", multiline=True, width=600)
            quick_start = field("Jam mulai aktual (HH:MM)", "")
            quick_end = field("Jam selesai aktual (HH:MM)", "")
            quick_attendance_area = ft.Column(spacing=8)
            quick_attendance_state = {
                "session_id": None, "slot_id": None, "slot": None,
                "session_detail_id": None, "session_detail": None,
            }
            quick_entry_area = ft.Column(spacing=8)

            def load_quick_attendance(session_id, slot):
                quick_attendance_state["session_id"] = session_id
                quick_attendance_state["slot_id"] = slot["slot_id"]
                quick_attendance_state["slot"] = slot
                quick_attendance_area.controls.clear()
                try:
                    roster = api.get(f"/classes/{slot['class_id']}/roster")
                    existing = api.get(
                        f"/journal-sessions/{session_id}/class-attendance"
                    )
                    quick_attendance_area.controls.append(
                        build_exception_attendance_form(
                            api, page, notify,
                            session_id,
                            slot["slot_id"],
                            user["id"],
                            roster,
                            existing,
                            lambda: load_quick_attendance(session_id, slot),
                            responsive_width(320),
                            combined_session=True,
                        )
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

            def refresh_quick_attendance(_=None):
                session_id = quick_attendance_state["session_id"]
                slot = quick_attendance_state["slot"]
                if not session_id or not slot:
                    notify("Belum ada sesi yang dapat dimuat ulang.", True)
                    return
                load_quick_attendance(session_id, slot)

            schedule_refresh_status = ft.Text(
                "",
                size=12,
                color=ft.Colors.GREY_700,
            )

            def display_teacher_schedule(result):
                current_schedule_area.controls.clear()
                current = result.get("current_slot")
                current_slot_data["slot"] = current
                quick_entry_area.controls.clear()
                if current:
                    if current.get("session_id"):
                        if quick_attendance_state["session_detail_id"] != current["session_id"]:
                            try:
                                quick_attendance_state["session_detail"] = api.get(
                                    f"/journal-sessions/{current['session_id']}"
                                )
                                quick_attendance_state["session_detail_id"] = current["session_id"]
                            except Exception as error:
                                quick_attendance_state["session_detail"] = None
                                quick_entry_area.controls.append(
                                    ft.Text(f"Detail materi terkunci tidak dapat dimuat: {error}")
                                )
                        detail = quick_attendance_state.get("session_detail") or {}
                        quick_entry_area.controls.extend([
                            ft.Text(
                                "JP sudah diisi oleh pengisi pertama. Isian terkunci; guru hanya dapat melihat dan mengisi absensi jika belum dikonfirmasi.",
                                color=ft.Colors.GREY_700,
                            ),
                            ft.Text(f"Materi: {detail.get('material', 'Detail belum tersedia')}"),
                            ft.Text(
                                f"Waktu tercatat: {detail.get('actual_start_time', '-')}-"
                                f"{detail.get('actual_end_time', '-')}"
                            ),
                        ])
                        if (
                            quick_attendance_state["session_id"] != current["session_id"]
                            or quick_attendance_state["slot_id"] != current["slot_id"]
                        ):
                            load_quick_attendance(current["session_id"], current)
                    else:
                        quick_entry_area.controls.extend([
                            ft.Text("Isi materi untuk mengunci JP ini."),
                            quick_material,
                            ft.Row([quick_start, quick_end], wrap=True),
                            button("Mulai / simpan sesi JP aktif", start_current_lesson, True),
                        ])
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
                    quick_entry_area.controls.append(
                        ft.Text("Tidak ada JP aktif untuk diisi saat ini.", color=ft.Colors.GREY_700)
                    )
                    quick_attendance_area.controls.clear()
                    quick_attendance_state.update({
                        "session_id": None, "slot_id": None, "slot": None,
                        "session_detail_id": None, "session_detail": None,
                    })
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

            daily_progress_area = ft.Column(spacing=10)
            daily_progress_state = {"data": None}

            def refresh_daily_progress(_=None):
                try:
                    progress = api.get("/teachers/me/daily-progress")
                    daily_progress_state["data"] = progress
                    daily_progress_area.controls.clear()
                    daily_progress_area.controls.append(ft.Row([
                        metric_card("Tugas mengajar", progress.get("total_tasks", 0)),
                        metric_card("JP terisi", progress.get("completed_tasks", 0)),
                    ], wrap=True, spacing=10))
                    for task in progress.get("tasks", []):
                        jp_label = ", ".join(
                            str(value) for value in task.get(
                                "jp_numbers", [task.get("jp_number")]
                            )
                        )
                        material_source = (
                            "Akun Kelas"
                            if task.get("material_source") == "CLASS_ACCOUNT"
                            else "Guru"
                        )
                        attendance_source = (
                            "Akun Kelas"
                            if task.get("attendance_source") == "CLASS_ACCOUNT"
                            else ("Guru" if task.get("attendance_source") == "TEACHER" else "tercatat")
                        )
                        status = {
                            "COMPLETE": f"JP TERISI • Materi: {material_source} • Absensi: {attendance_source}",
                            "MATERIAL_SAVED": f"Materi diisi {material_source} • Absensi belum dikonfirmasi",
                            "NOT_STARTED": "Belum diisi",
                        }.get(task.get("status"), task.get("status"))

                        def open_task_in_classroom(
                            _, selected_task=task, selected_jp_label=jp_label
                        ):
                            try:
                                selected_task_state["task"] = selected_task
                                journal_choice.value = (
                                    str(selected_task["journal_id"])
                                    if selected_task.get("journal_id") else None
                                )
                                journal_note = (
                                    "Jurnal harian sudah tersedia."
                                    if selected_task.get("journal_id")
                                    else "Jurnal akan dibuat otomatis saat guru menyimpan materi."
                                )
                                selected_task_info.value = (
                                    f"{selected_task['class_name']} • "
                                    f"{selected_task.get('subject_name') or 'Mapel belum ditentukan'} • "
                                    f"JP {selected_jp_label}. Mapel dan jadwal mengikuti assignment Admin. "
                                    f"{journal_note}"
                                )
                                task_session_state["task"] = selected_task
                                task_session_state["session_id"] = selected_task.get("session_id")
                                material.value = selected_task.get("material") or ""
                                material.disabled = bool(selected_task.get("session_id"))
                                attendance_form.controls.clear()
                                if selected_task.get("session_id"):
                                    load_task_attendance()
                                else:
                                    attendance_form.controls.append(
                                        ft.Text("Langkah 1: isi materi, lalu tekan Simpan materi untuk membuka formulir absensi.")
                                    )
                                select_index = next(
                                    index for index, (title, _) in enumerate(sections)
                                    if title == "Ruang kelas"
                                )
                                select_section(select_index)
                                notify(
                                    f"Ruang kelas dibuka: {selected_task['class_name']} • "
                                    f"JP {selected_jp_label}."
                                )
                            except Exception as error:
                                notify(str(error), True)

                        daily_progress_area.controls.append(ft.Container(
                            content=ft.Column([
                                ft.Row([
                                    ft.Text(task["class_name"], weight=ft.FontWeight.BOLD),
                                    ft.Text(f"JP {jp_label}", color=ft.Colors.BLUE_700),
                                ], alignment=ft.MainAxisAlignment.SPACE_BETWEEN, wrap=True),
                                ft.Text(task.get("subject_name") or "Mapel belum ditentukan"),
                                ft.Text(
                                    f"{task.get('start_time', '-')}–{task.get('end_time', '-')} • {status}",
                                    size=12, color=ft.Colors.GREY_700,
                                ),
                                button(
                                    (
                                        "Lihat ringkasan JP"
                                        if task.get("status") == "COMPLETE"
                                        else ("Lanjutkan absensi" if task.get("session_id") else "Isi JP")
                                    ),
                                    open_task_in_classroom,
                                    True,
                                ),
                            ], spacing=6),
                            padding=12,
                            bgcolor=ft.Colors.GREY_50,
                            border=ft.Border.all(1, ft.Colors.GREY_200),
                            border_radius=10,
                        ))
                    if not progress.get("tasks"):
                        daily_progress_area.controls.append(ft.Text("Tidak ada tugas mengajar yang ditugaskan kepada Anda hari ini."))
                    page.update()
                except Exception as error:
                    daily_progress_area.controls = [ft.Text(f"Gagal memuat progres harian: {error}")]
                    page.update()

            def confirm_daily_work(_=None):
                try:
                    result = api.post("/teachers/me/daily-confirmation", {})
                    notify(result.get("message", "Pekerjaan harian berhasil dikonfirmasi."))
                    refresh_daily_progress()
                except Exception as error:
                    notify(str(error), True)

            section("Tugas mengajar hari ini", [
                ft.Text("Setiap kartu adalah satu JP dari jadwal Admin. Isi materi dan absensi pada JP yang sama untuk mengubah status menjadi JP TERISI."),
                button("Perbarui progres", refresh_daily_progress),
                daily_progress_area,
            ])
            refresh_daily_progress()

            duty_rosters = load_data("/duty-rosters", {"duty_date": str(date.today())})
            is_duty_teacher = any(
                roster["teacher_user_id"] == user["id"]
                for roster in duty_rosters
            )
            inbox = load_data("/reviews/inbox") if is_duty_teacher else []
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
            if is_duty_teacher:
                section("Antrean pemeriksaan guru piket", [
                    ft.Text(
                        "Anda ditugaskan sebagai guru piket hari ini.",
                        color=ft.Colors.GREEN_700,
                        size=12,
                    ),
                    *(review_controls or [
                        ft.Text("Tidak ada jurnal yang menunggu pemeriksaan.")
                    ]),
                ])
            else:
                section("Antrean pemeriksaan guru piket", [
                    ft.Text(
                        "Anda tidak ditugaskan sebagai guru piket hari ini.",
                        color=ft.Colors.GREY_700,
                    ),
                    ft.Text(
                        "Antrean pemeriksaan jurnal akan muncul saat Anda dijadwalkan sebagai guru piket.",
                        color=ft.Colors.GREY_700,
                        size=12,
                    ),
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
                label="Jurnal kelas terkait tugas",
                width=responsive_width(320),
                options=journal_options,
                disabled=True,
            )
            material = field("Materi pembelajaran", multiline=True, width=600)
            slot_checks = []
            schedule_slots_by_id = {}
            schedule_info = ft.Column(spacing=4)
            selected_task_state = {"task": None}
            task_session_state = {"task": None, "session_id": None}

            def return_to_teacher_tasks():
                refresh_daily_progress()
                task_index = next(
                    index for index, (title, _panel) in enumerate(sections)
                    if title == "Tugas mengajar hari ini"
                )
                select_section(task_index)

            def load_task_attendance():
                selected_task = task_session_state.get("task")
                session_id = task_session_state.get("session_id")
                if not selected_task or not session_id:
                    attendance_form.controls = [
                        ft.Text("Simpan materi terlebih dahulu untuk membuka absensi.")
                    ]
                    page.update()
                    return
                attendance_form.controls.clear()
                try:
                    roster = api.get(f"/classes/{selected_task['class_id']}/roster")
                    existing_records = api.get(
                        f"/journal-sessions/{session_id}/class-attendance"
                    )
                    attendance_form.controls.append(
                        build_exception_attendance_form(
                            api, page, notify, session_id,
                            selected_task["slot_id"], user["id"],
                            roster, existing_records,
                            on_task_attendance_saved,
                            responsive_width(320),
                            combined_session=True,
                        )
                    )
                except Exception as error:
                    attendance_form.controls.extend([
                        ft.Text(f"Absensi gagal dimuat: {error}", color=ft.Colors.RED_700),
                        button("Coba muat ulang absensi", lambda _: load_task_attendance()),
                    ])
                page.update()

            def on_task_attendance_saved():
                notify("JP berhasil dikonfirmasi. Materi dan absensi sudah tersimpan.")
                return_to_teacher_tasks()

            def save_task_material(_):
                selected_task = task_session_state.get("task")
                if not selected_task:
                    notify("Pilih tugas dari kartu Tugas Mengajar Hari Ini.", True)
                    return
                if task_session_state.get("session_id"):
                    load_task_attendance()
                    return
                if not material.value or not material.value.strip():
                    notify("Materi pembelajaran wajib diisi.", True)
                    return
                try:
                    result = api.post("/teachers/me/current-session", {
                        "slot_id": selected_task["slot_id"],
                        "material": material.value.strip(),
                    })
                    task_session_state["session_id"] = result["id"]
                    material.disabled = True
                    selected_task["session_id"] = result["id"]
                    selected_task["material"] = material.value.strip()
                    notify("Materi tersimpan. Lanjutkan dengan mengisi dan mengonfirmasi absensi.")
                    refresh_daily_progress()
                    load_task_attendance()
                except Exception as error:
                    notify(f"Materi gagal disimpan: {error}", True)

            selected_task_info = ft.Text(
                "Buka ruang kelas melalui kartu tugas agar kelas, mapel, dan JP terpilih otomatis.",
                color=ft.Colors.GREY_700,
                size=12,
            )

            def load_journal_slots(_):
                slot_checks.clear()
                schedule_slots_by_id.clear()
                schedule_info.controls.clear()
                selected_task = selected_task_state.get("task")
                if journal_choice.value:
                    selected_journal = next(
                        item for item in journals if item["id"] == int(journal_choice.value)
                    )
                    class_id = selected_journal["class_id"]
                    schedule_date = selected_journal["journal_date"]
                elif selected_task:
                    class_id = selected_task["class_id"]
                    schedule_date = (
                        daily_progress_state.get("data", {}).get("progress_date")
                        or str(date.today())
                    )
                else:
                    notify("Buka ruang kelas dari kartu tugas mengajar terlebih dahulu.", True)
                    return
                schedule = load_data(
                    f"/classes/{class_id}/daily-schedule",
                    {"on_date": schedule_date},
                    fallback={},
                )
                for slot in schedule.get("slots", []):
                    if (
                        slot["slot_type"] != "LESSON"
                        or slot["jp_number"] is None
                        or slot.get("scheduled_teacher_id") != user["id"]
                    ):
                        continue
                    label = (
                        f"JP {slot['jp_number']} • {slot['start_time']}-{slot['end_time']} • "
                        f"{slot['subject_name'] or 'Mapel belum diatur'} • "
                        f"{slot['scheduled_teacher_name'] or 'Guru belum diatur'}"
                    )
                    schedule_slots_by_id[int(slot["slot_id"])] = slot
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
                    selected_slots = [
                        int(check.data) for check in slot_checks if check.value
                    ]
                    if not selected_slots:
                        raise RuntimeError("Pilih minimal satu JP.")
                    selected_schedule = [
                        schedule_slots_by_id[slot_id]
                        for slot_id in selected_slots
                        if slot_id in schedule_slots_by_id
                    ]
                    if len(selected_schedule) != len(selected_slots):
                        raise RuntimeError("Jadwal JP tidak lengkap. Muat ulang tugas ini.")
                    selected_schedule.sort(key=lambda item: item["start_time"])
                    if not journal_choice.value:
                        selected_task = selected_task_state.get("task")
                        if not selected_task or len(selected_slots) != 1:
                            raise RuntimeError(
                                "Jurnal belum tersedia. Simpan satu JP dari kartu tugas terlebih dahulu."
                            )
                        result = api.post("/teachers/me/current-session", {
                            "slot_id": selected_slots[0],
                            "material": material.value.strip(),
                        })
                        refreshed_journals = api.get("/journals")
                        journals[:] = refreshed_journals
                        journal_choice.options = [
                            ft.DropdownOption(
                                key=str(item["id"]),
                                text=(
                                    f"#{item['id']} • "
                                    f"{class_names.get(item['class_id'], 'Kelas')} • "
                                    f"{item['journal_date']} • {item['status']}"
                                ),
                            )
                            for item in journals if item["status"] == "DRAFT"
                        ]
                        journal_choice.value = str(result["journal_id"])
                    else:
                        result = api.post(
                            f"/journals/{int(journal_choice.value)}/sessions",
                            {
                                "slot_ids": selected_slots,
                                "teacher_id": user["id"],
                                "material": material.value.strip(),
                                # Waktu internal mengikuti jadwal Admin;
                                # guru tidak diminta mengisi jam aktual.
                                "actual_start_time": selected_schedule[0]["start_time"],
                                "actual_end_time": selected_schedule[-1]["end_time"],
                            },
                        )
                    notify(f"Sesi pembelajaran berhasil dibuat. ID sesi: {result['id']}")
                    load_sessions(None)
                    refresh_daily_progress()
                except Exception as error:
                    notify(str(error), True)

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
                    (item for item in loaded_sessions if str(item["id"]) == session_choice.value),
                    None,
                )
                attendance_rows.clear()
                attendance_form.controls.clear()
                if selected is None:
                    material.disabled = False
                    attendance_form.controls.append(ft.Text("Pilih tugas dari halaman Tugas Mengajar Hari Ini terlebih dahulu."))
                    page.update()
                    return
                material.value = selected.get("material", "")
                material.disabled = True
                selected_journal = next(
                    item for item in journals if item["id"] == int(journal_choice.value)
                )
                try:
                    roster = api.get(f"/classes/{selected_journal['class_id']}/roster")
                    existing_records = api.get(f"/journal-sessions/{selected['id']}/class-attendance")
                    attendance_form.controls.append(build_exception_attendance_form(
                        api, page, notify, selected["id"], selected["slot_ids"][0],
                        user["id"], roster, existing_records,
                        lambda: load_session_options(None), responsive_width(320),
                        combined_session=True,
                    ))
                except Exception as error:
                    attendance_form.controls.append(ft.Text(f"Gagal memuat absensi sesi: {error}"))
                    notify(str(error), True)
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

            section("Ruang kelas", [
                selected_task_info,
                ft.Text("1. Materi pembelajaran", weight=ft.FontWeight.BOLD),
                material,
                button("Simpan materi pembelajaran", save_task_material, True),
                ft.Divider(),
                ft.Text("2. Absensi kelas", weight=ft.FontWeight.BOLD),
                ft.Text(
                    "Masukkan nomor absen siswa yang Sakit, Izin, Dispensasi, atau Alfa. "
                    "Nomor lain otomatis dihitung Hadir."
                ),
                attendance_form,
                ft.Divider(),
                button("Kembali ke tugas mengajar", lambda _: return_to_teacher_tasks()),
            ])

        else:
            section("Akun tidak dikenali", [
                ft.Text("Role akun ini belum didukung oleh tampilan JejakKBM.")
            ])

        if sections:
            correction_section = next(
                (item for item in sections if item[0] == "Koreksi JP terkunci"),
                None,
            )
            if correction_section is not None:
                sections = [
                    item for item in sections
                    if item[0] != "Koreksi JP terkunci"
                ]
                sections.append(correction_section)

            # Navigation order is intentional: UMUM, Pengguna, Jadwal,
            # Laporan, then locked-JP correction at the very bottom.
            section_map = {title: panel for title, panel in sections}
            ordered_titles = [
                "Ringkasan hari ini",
                "Direktori akun",
                "Akun Admin",
                "Akun Guru",
                "Akun Kelas",
                "Pengelolaan akun",
                "Mapel",
                "Jadwal semester",
                "Penugasan guru piket",
            ]
            ordered = [
                (title, section_map.pop(title))
                for title in ordered_titles if title in section_map
            ]
            sections = ordered + [
                item for item in sections
                if item[0] in section_map and item[0] != "Koreksi JP terkunci"
            ]
            if correction_section is not None:
                sections.append(correction_section)

            content_area = ft.Column(
                controls=[sections[0][1]],
                spacing=16,
                # Scroll tetap aktif, tetapi indikator abu-abu disembunyikan
                # khusus untuk Akun Kelas agar seluruh konten tetap terjangkau.
                scroll=(
                    ft.ScrollMode.HIDDEN
                    if role == "class_officer"
                    else ft.ScrollMode.AUTO
                ),
                expand=True,
            )
            navigation_buttons = []

            def select_section(index):
                content_area.controls = [sections[index][1]]
                if sections[index][0] == "Koreksi JP terkunci":
                    load_cutoff_report()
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
                "Ringkasan hari ini": "UMUM",
                "Akun Admin": "Pengguna",
                "Akun Guru": "Pengguna",
                "Akun Kelas": "Pengguna",
                "Pengelolaan akun": "Pengguna",
                "Direktori akun": "UMUM",
                "Mapel": "Jadwal",
                "Jadwal semester": "Jadwal",
                "Penugasan guru piket": "Jadwal",
                "Rekap Absensi": "Laporan",
                "Rekap KBM": "Laporan",
            }
            officer_groups = {
                "Jadwal & jurnal hari ini": "Jurnal",
            }
            teacher_groups = {
                "Tugas mengajar hari ini": "Kegiatan mengajar",
                "Ruang kelas": "Kegiatan mengajar",
                "Antrean pemeriksaan guru piket": "Pemeriksaan jurnal",
            }
            group_map = {
                "admin": admin_groups,
                "class_officer": officer_groups,
                "teacher": teacher_groups,
            }.get(role, {})
            sidebar_controls = []
            previous_group = None

            for index, (title, _) in enumerate(sections):
                group_name = group_map.get(title, "UMUM")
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
                )
                section_selector.on_change = (
                    lambda event: select_section(int(event.control.value))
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
                        scroll=(
                            ft.ScrollMode.HIDDEN
                            if role == "class_officer"
                            else ft.ScrollMode.AUTO
                        ),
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
