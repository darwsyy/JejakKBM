import flet as ft

from frontend.app import (
    default_schedule_slot_type,
    main,
    suggest_next_schedule_values,
    validate_schedule_week_draft,
)
from frontend.schedule_excel import export_schedule_xlsx, import_schedule_xlsx


class FakePage:
    def __init__(self):
        self.controls = []
        self.services = []
        self.width = None
        self.height = 900

    def add(self, *controls):
        self.controls.extend(controls)

    def clean(self):
        self.controls.clear()

    def update(self):
        pass


def test_main_registers_file_picker_as_page_service():
    page = FakePage()

    main(page)

    assert len(page.services) == 1
    assert isinstance(page.services[0], ft.FilePicker)
    assert all(not isinstance(control, ft.FilePicker) for control in page.controls)


def test_main_builds_login_screen_without_network_access():
    page = FakePage()

    main(page)

    assert page.controls
    assert any(isinstance(control, ft.Container) for control in page.controls)



def test_special_weekday_slot_types_are_suggested_automatically():
    assert default_schedule_slot_type("Monday", 1) == "ASSEMBLY"
    assert default_schedule_slot_type("Friday", 1) == "COCURRICULAR"
    assert default_schedule_slot_type("Friday", 2) == "COCURRICULAR"
    assert default_schedule_slot_type("Friday", 3) == "LESSON"
    assert default_schedule_slot_type("Tuesday", 1) == "LESSON"


def test_schedule_suggestions_start_at_first_jp_for_empty_day():
    assert suggest_next_schedule_values([]) == {
        "slot_order": 1,
        "jp_number": 1,
        "start_time": "07:00",
        "end_time": "07:45",
    }


def test_schedule_suggestions_advance_after_existing_slots():
    slots = [
        {
            "slot_order": 1,
            "jp_number": 1,
            "start_time": "07:00",
            "end_time": "07:45",
            "slot_type": "LESSON",
        },
        {
            "slot_order": 3,
            "jp_number": None,
            "start_time": "07:45",
            "end_time": "08:00",
            "slot_type": "BREAK",
        },
        {
            "slot_order": 4,
            "jp_number": 2,
            "start_time": "08:00",
            "end_time": "08:45",
            "slot_type": "LESSON",
        },
    ]

    assert suggest_next_schedule_values(slots) == {
        "slot_order": 5,
        "jp_number": 3,
        "start_time": "08:45",
        "end_time": "09:30",
    }


def test_weekly_schedule_draft_validator_accepts_separate_days_and_breaks():
    slots = [
        {
            "day_of_week": "Monday", "slot_order": 1, "jp_number": 1,
            "start_time": "07:00", "end_time": "07:45", "slot_type": "ASSEMBLY",
        },
        {
            "day_of_week": "Monday", "slot_order": 2, "jp_number": None,
            "start_time": "10:00", "end_time": "10:15", "slot_type": "BREAK",
        },
        {
            "day_of_week": "Tuesday", "slot_order": 1, "jp_number": 1,
            "start_time": "07:00", "end_time": "07:45", "slot_type": "LESSON",
        },
    ]

    assert validate_schedule_week_draft(slots) == []


def test_weekly_schedule_draft_validator_rejects_invalid_time_format():
    slots = [{
        "day_of_week": "Tuesday", "slot_order": 1, "jp_number": 1,
        "start_time": "27:00", "end_time": "27:45", "slot_type": "LESSON",
    }]

    errors = validate_schedule_week_draft(slots)

    assert any("format waktu harus HH:MM" in error for error in errors)


def test_weekly_schedule_draft_validator_rejects_invalid_special_day_slots():
    slots = [
        {
            "day_of_week": "Monday", "slot_order": 1, "jp_number": 1,
            "start_time": "07:00", "end_time": "07:45", "slot_type": "LESSON",
        },
        {
            "day_of_week": "Friday", "slot_order": 1, "jp_number": 1,
            "start_time": "07:00", "end_time": "07:45", "slot_type": "LESSON",
        },
    ]

    errors = validate_schedule_week_draft(slots)

    assert any("Senin JP 1 wajib berupa Apel" in error for error in errors)
    assert any("Jumat JP 1 dan JP 2 wajib bertipe Kokurikuler" in error for error in errors)


def test_weekly_schedule_draft_validator_rejects_duplicate_jp_and_overlap():
    slots = [
        {
            "day_of_week": "Monday", "slot_order": 1, "jp_number": 1,
            "start_time": "07:00", "end_time": "07:45", "slot_type": "LESSON",
        },
        {
            "day_of_week": "Monday", "slot_order": 2, "jp_number": 1,
            "start_time": "07:30", "end_time": "08:15", "slot_type": "LESSON",
        },
    ]

    errors = validate_schedule_week_draft(slots)

    assert any("duplikat" in error for error in errors)
    assert any("bertabrakan" in error for error in errors)


def test_schedule_excel_round_trip_preserves_slot_and_assignments():
    subjects = [{"id": 3, "name": "Matematika"}]
    teachers = [{
        "id": 7, "username": "guru7", "full_name": "Guru Tujuh",
    }]
    slots = [{
        "id": 12,
        "day_of_week": "Tuesday",
        "slot_order": 1,
        "jp_number": 1,
        "start_time": "07:00",
        "end_time": "07:45",
        "slot_type": "LESSON",
        "subject_id": 3,
        "teacher_id": 7,
    }]

    content = export_schedule_xlsx(1, "X TKJ 1", slots, subjects, teachers)
    imported = import_schedule_xlsx(content, 1, subjects, teachers)

    assert len(imported) == 1
    assert imported[0]["id"] == 12
    assert imported[0]["subject_id"] == 3
    assert imported[0]["teacher_id"] == 7
    assert imported[0]["day_of_week"] == "Tuesday"


def test_schedule_excel_import_rejects_wrong_class():
    content = export_schedule_xlsx(1, "X TKJ 1", [], [], [])

    try:
        import_schedule_xlsx(content, 2, [], [])
    except ValueError as error:
        assert "bukan kelas yang dipilih" in str(error)
    else:
        raise AssertionError("Import seharusnya menolak ID kelas yang berbeda.")


class FakeApi:
    def __init__(self, role, user_id):
        self.token = None
        self.role = role
        self.user_id = user_id
        self.calls = []
        self.roster_failures = 0
        self.week_schedule = []
        self.current_slot = {
            "slot_id": 11,
            "class_id": 1,
            "class_name": "MVP",
            "jp_number": 1,
            "subject_name": "Matematika",
            "session_id": None,
            "start_time": "07:00",
            "end_time": "07:45",
            "journal_status": "DRAFT",
        }

    def post(self, path, data):
        self.calls.append(("POST", path, data))
        if path == "/auth/login":
            return {
                "access_token": "test-token",
                "user": {
                    "id": self.user_id,
                    "username": "test-user",
                    "full_name": "Pengguna Uji",
                    "role": self.role,
                },
            }
        if path == "/teachers/me/current-session":
            return {"id": 91}
        if path == "/journals":
            return {"id": 31, "journal_date": data["journal_date"]}
        raise AssertionError(f"Unexpected POST: {path}")

    def get(self, path, params=None):
        self.calls.append(("GET", path, params))
        if path == "/dashboard/daily":
            return {
                "report_date": "2026-11-29",
                "total_classes": 3,
                "total_journals": 2,
                "status_counts": {
                    "DRAFT": 1,
                    "SUBMITTED": 0,
                    "RESUBMITTED": 0,
                    "REVISION_REQUIRED": 0,
                    "APPROVED": 1,
                    "REJECTED": 0,
                },
                "missing_classes": ["X TKJ 3"],
            }
        if path == "/users":
            return []
        if path == "/subjects":
            return []
        if path == "/classes":
            return [{"id": 1, "name": "MVP", "academic_year": "2026/2027"}]
        if path == "/classes/1/schedule-week":
            return list(self.week_schedule)
        if path == "/journals":
            return []
        if path == "/classes/1/officer-current":
            return {"user_id": self.user_id}
        if path == "/notifications":
            return []
        if path == "/teachers/me/current-schedule":
            return {
                "current_date": "2026-11-29",
                "current_time": "07:15",
                "current_slot": self.current_slot,
                "today_slots": [],
            }
        if path == "/duty-rosters":
            return []
        if path == "/classes/1/roster":
            if self.roster_failures:
                self.roster_failures -= 1
                raise RuntimeError("503: simulasi gangguan roster")
            return [{"attendance_number": 1, "is_active": True}]
        if path == "/journal-sessions/91/class-attendance":
            return []
        raise AssertionError(f"Unexpected GET: {path}")

    def put(self, path, data=None):
        self.calls.append(("PUT", path, data))
        if path == "/classes/1/schedule-week":
            return {
                "saved_slots": len(data["slots"]),
                "deleted_slots": 0,
            }
        return None

    def request(self, method, path, data=None, params=None):
        self.calls.append((method, path, data))
        return None


class InteractiveFakePage(FakePage):
    def run_task(self, handler, *args, **kwargs):
        handler(*args, **kwargs).close()


def _walk_flet_controls(value, seen=None):
    if seen is None:
        seen = set()
    if id(value) in seen:
        return
    seen.add(id(value))
    if isinstance(value, ft.Control):
        yield value
        for child in getattr(value, "_values", {}).values():
            yield from _walk_flet_controls(child, seen)
        yield from _walk_flet_controls(getattr(value, "content", None), seen)
        for child in getattr(value, "controls", []) or []:
            yield from _walk_flet_controls(child, seen)
    elif isinstance(value, (list, tuple)):
        for child in value:
            yield from _walk_flet_controls(child, seen)


def _find_button(page, label):
    return next(
        control for control in _walk_flet_controls(page.controls)
        if isinstance(control, ft.Button) and control.content == label
    )


def _find_field(page, label):
    return next(
        control for control in _walk_flet_controls(page.controls)
        if isinstance(control, ft.TextField) and control.label == label
    )


def _find_dropdown(page, label):
    return next(
        control for control in _walk_flet_controls(page.controls)
        if isinstance(control, ft.Dropdown) and control.label == label
    )


def _click(page, label):
    control = _find_button(page, label)
    assert control.on_click is not None
    control.on_click(None)


def test_admin_can_edit_and_save_a_weekly_schedule_draft(monkeypatch):
    fake_api = FakeApi("admin", 1)
    monkeypatch.setattr("frontend.app.ApiClient", lambda: fake_api)
    page = InteractiveFakePage()

    main(page)
    _find_field(page, "Username").value = "admin"
    _find_field(page, "Password").value = "password"
    _click(page, "Masuk")
    _click(page, "Editor jadwal mingguan")

    _click(page, "Slot baru")
    _find_dropdown(page, "Hari").value = "Tuesday"
    _find_field(page, "Nomor JP").value = "1"
    _find_field(page, "Mulai").value = "07:00"
    _find_field(page, "Selesai").value = "07:45"
    _click(page, "Terapkan ke draft")
    _click(page, "Salin slot")
    _find_dropdown(page, "Hari").value = "Wednesday"
    _click(page, "Tempel slot")
    _click(page, "Simpan seluruh jadwal")

    save_calls = [
        call for call in fake_api.calls
        if call[0] == "PUT" and call[1] == "/classes/1/schedule-week"
    ]
    assert len(save_calls) == 1
    assert len(save_calls[0][2]["slots"]) == 2
    assert {slot["day_of_week"] for slot in save_calls[0][2]["slots"]} == {
        "Tuesday", "Wednesday",
    }


def test_admin_can_duplicate_a_weekday_in_the_schedule_draft(monkeypatch):
    fake_api = FakeApi("admin", 1)
    fake_api.week_schedule = [{
        "id": 8,
        "class_id": 1,
        "day_of_week": "Tuesday",
        "slot_order": 1,
        "jp_number": 1,
        "start_time": "07:00",
        "end_time": "07:45",
        "slot_type": "LESSON",
        "teacher_id": None,
        "teacher_name": None,
        "subject_id": None,
        "subject_name": None,
    }]
    monkeypatch.setattr("frontend.app.ApiClient", lambda: fake_api)
    page = InteractiveFakePage()

    main(page)
    _find_field(page, "Username").value = "admin"
    _find_field(page, "Password").value = "password"
    _click(page, "Masuk")
    _click(page, "Editor jadwal mingguan")
    _find_dropdown(page, "Hari").value = "Tuesday"
    _find_dropdown(page, "Hari tujuan duplikasi").value = "Wednesday"
    _click(page, "Duplikasi hari")
    _click(page, "Simpan seluruh jadwal")

    save_call = next(
        call for call in fake_api.calls
        if call[0] == "PUT" and call[1] == "/classes/1/schedule-week"
    )
    assert len(save_call[2]["slots"]) == 2
    assert {slot["day_of_week"] for slot in save_call[2]["slots"]} == {
        "Tuesday", "Wednesday",
    }


def test_admin_cannot_accidentally_discard_unsaved_schedule_draft(monkeypatch):
    fake_api = FakeApi("admin", 1)
    monkeypatch.setattr("frontend.app.ApiClient", lambda: fake_api)
    page = InteractiveFakePage()

    main(page)
    _find_field(page, "Username").value = "admin"
    _find_field(page, "Password").value = "password"
    _click(page, "Masuk")
    _click(page, "Editor jadwal mingguan")

    initial_loads = sum(
        call[0] == "GET" and call[1] == "/classes/1/schedule-week"
        for call in fake_api.calls
    )
    _click(page, "Slot baru")
    _click(page, "Muat ulang")

    blocked_loads = sum(
        call[0] == "GET" and call[1] == "/classes/1/schedule-week"
        for call in fake_api.calls
    )
    assert blocked_loads == initial_loads

    _click(page, "Buang draft & muat ulang")
    discarded_loads = sum(
        call[0] == "GET" and call[1] == "/classes/1/schedule-week"
        for call in fake_api.calls
    )
    assert discarded_loads == initial_loads + 1


def test_admin_dashboard_shows_daily_metrics_and_navigation(monkeypatch):
    fake_api = FakeApi("admin", 1)
    monkeypatch.setattr("frontend.app.ApiClient", lambda: fake_api)
    page = InteractiveFakePage()

    main(page)
    _find_field(page, "Username").value = "admin"
    _find_field(page, "Password").value = "password"
    _click(page, "Masuk")

    visible_text = [
        control.value for control in _walk_flet_controls(page.controls)
        if isinstance(control, ft.Text)
    ]
    assert "Total kelas" in visible_text
    assert "Jurnal tercatat" in visible_text
    assert "Belum membuat" in visible_text
    assert "X TKJ 3" in visible_text
    assert "PENGGUNA" in visible_text
    assert "DATA MASTER" in visible_text
    assert "JADWAL" in visible_text
    assert "LAPORAN" in visible_text

    # Header tidak boleh memiliki spacer expand yang menelan ruang dashboard.
    assert len(page.controls) == 3
    dashboard_header = page.controls[0]
    assert isinstance(dashboard_header, ft.Row)
    assert len(dashboard_header.controls) == 2
    assert not any(
        isinstance(control, ft.Container) and control.expand
        for control in dashboard_header.controls
    )
    dashboard_body = page.controls[2]
    assert isinstance(dashboard_body, ft.Row)
    assert dashboard_body.height >= 320
    sidebar, content_panel = dashboard_body.controls
    assert sidebar.height == dashboard_body.height
    assert content_panel.height == dashboard_body.height
    assert sidebar.content.scroll == ft.ScrollMode.AUTO
    assert content_panel.content.scroll == ft.ScrollMode.AUTO
    assert content_panel.content.expand is True

    _click(page, "Data pengguna")
    visible_text = [
        control.value for control in _walk_flet_controls(page.controls)
        if isinstance(control, ft.Text)
    ]
    assert "Jumlah akun: 0" in visible_text


def test_class_officer_frontend_loads_assignment_and_creates_journal(monkeypatch):
    fake_api = FakeApi("class_officer", 7)
    monkeypatch.setattr("frontend.app.ApiClient", lambda: fake_api)
    page = InteractiveFakePage()

    main(page)
    _find_field(page, "Username").value = "test-user"
    _find_field(page, "Password").value = "password"
    _click(page, "Masuk")
    _click(page, "Buat jurnal harian")

    class_choice = _find_dropdown(page, "Kelas yang ditugaskan")
    assert [option.key for option in class_choice.options] == ["1"]
    class_choice.value = "1"
    _click(page, "Buat / buka jurnal")

    journal_calls = [
        call for call in fake_api.calls
        if call[0] == "POST" and call[1] == "/journals"
    ]
    assert len(journal_calls) == 1
    assert journal_calls[0][2]["class_id"] == 1
    assert journal_calls[0][2]["officer_user_id"] == 7


def test_teacher_quick_attendance_can_retry_after_roster_network_error(monkeypatch):
    fake_api = FakeApi("teacher", 9)
    fake_api.roster_failures = 1
    monkeypatch.setattr("frontend.app.ApiClient", lambda: fake_api)
    page = InteractiveFakePage()

    main(page)
    _find_field(page, "Username").value = "test-user"
    _find_field(page, "Password").value = "password"
    _click(page, "Masuk")
    _click(page, "Jadwal mengajar hari ini")

    _find_field(page, "Materi pembelajaran").value = "Materi uji"
    _click(page, "Mulai / simpan sesi JP aktif")

    assert any(
        "Gagal memuat data absensi" in getattr(control, "value", "")
        for control in _walk_flet_controls(page.controls)
        if isinstance(control, ft.Text)
    )
    _click(page, "Muat ulang absensi")

    assert any(
        call[0] == "GET" and call[1] == "/classes/1/roster"
        for call in fake_api.calls
    )
    assert _find_button(page, "Simpan absensi kelas")
    _click(page, "Simpan absensi kelas")
    attendance_calls = [
        call for call in fake_api.calls
        if call[0] == "POST"
        and call[1] == "/journal-sessions/91/class-attendance"
    ]
    assert len(attendance_calls) == 1
    assert attendance_calls[0][2]["slot_id"] == 11
    assert attendance_calls[0][2]["records"] == [
        {"attendance_number": 1, "attendance_status": "PRESENT"}
    ]
