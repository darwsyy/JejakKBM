import flet as ft

from frontend.app import main, suggest_next_schedule_values


class FakePage:
    def __init__(self):
        self.controls = []
        self.services = []
        self.width = None

    def add(self, *controls):
        self.controls.extend(controls)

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



class FakeApi:
    def __init__(self, role, user_id):
        self.token = None
        self.role = role
        self.user_id = user_id
        self.calls = []
        self.roster_failures = 0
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
        if path == "/classes":
            return [{"id": 1, "name": "MVP", "academic_year": "2026/2027"}]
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


def test_class_officer_frontend_loads_assignment_and_creates_journal(monkeypatch):
    fake_api = FakeApi("class_officer", 7)
    monkeypatch.setattr("frontend.app.ApiClient", lambda: fake_api)
    page = InteractiveFakePage()

    main(page)
    _find_field(page, "Username").value = "test-user"
    _find_field(page, "Password").value = "password"
    _click(page, "Masuk")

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
