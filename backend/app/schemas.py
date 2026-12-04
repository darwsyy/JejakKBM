from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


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
FIXED_BREAK_TIMES = {("10:00", "10:15"), ("12:30", "13:00")}


class UserCreate(BaseModel):
    username: str = Field(min_length=3, max_length=50)
    full_name: str = Field(min_length=2, max_length=100)
    role: Literal["admin", "class_officer", "teacher"]


class UserUpdate(BaseModel):
    full_name: str = Field(min_length=2, max_length=100)


class UserResponse(BaseModel):
    id: int
    username: str
    full_name: str
    role: str
    is_active: bool

    model_config = ConfigDict(from_attributes=True)


class ClassroomCreate(BaseModel):
    name: str = Field(min_length=2, max_length=50)
    academic_year: str = Field(min_length=4, max_length=20)


class ClassroomWithOfficerCreate(ClassroomCreate):
    officer_full_name: str | None = Field(default=None, min_length=2, max_length=100)
    officer_password: str = Field(min_length=8, max_length=128)
    roster_size: int = Field(default=40, ge=1, le=60)


class TeacherAccountCreate(BaseModel):
    username: str = Field(min_length=3, max_length=50)
    full_name: str = Field(min_length=2, max_length=100)
    password: str = Field(min_length=8, max_length=128)
    teacher_code: str = Field(min_length=2, max_length=30)


class ClassroomResponse(BaseModel):
    id: int
    name: str
    academic_year: str

    model_config = ConfigDict(from_attributes=True)


class ClassOfficerResponse(BaseModel):
    class_id: int
    class_name: str
    user_id: int
    username: str
    full_name: str


class ScheduleSlotData(BaseModel):
    day_of_week: Literal[
        "Monday", "Tuesday", "Wednesday", "Thursday",
        "Friday", "Saturday", "Sunday",
    ]
    slot_order: int = Field(ge=1)
    jp_number: int | None = Field(default=None, ge=1, le=11)
    start_time: str = Field(pattern=r"^([01][0-9]|2[0-3]):[0-5][0-9]$")
    end_time: str = Field(pattern=r"^([01][0-9]|2[0-3]):[0-5][0-9]$")
    slot_type: Literal[
        "LESSON", "ASSEMBLY", "COCURRICULAR",
        "BREAK", "FREE", "SPECIAL_EVENT",
    ]

    @model_validator(mode="after")
    def validate_schedule_time(self):
        start = datetime.strptime(self.start_time, "%H:%M")
        end = datetime.strptime(self.end_time, "%H:%M")

        if end <= start:
            raise ValueError("Jam selesai harus setelah jam mulai.")

        if self.slot_type == "LESSON" and self.jp_number is None:
            raise ValueError("Slot LESSON wajib memiliki nomor JP.")

        if self.jp_number is not None:
            duration = (end - start).total_seconds() / 60
            expected_duration = 45 if self.jp_number <= 7 else 40
            if duration != expected_duration:
                raise ValueError(
                    f"JP {self.jp_number} harus berdurasi {expected_duration} menit."
                )

        if self.slot_type == "BREAK":
            if self.jp_number is not None or (self.start_time, self.end_time) not in FIXED_BREAK_TIMES:
                raise ValueError(
                    "Istirahat merupakan slot tetap 10:00-10:15 atau 12:30-13:00, tanpa nomor JP."
                )

        return self


class ScheduleSlotCreate(ScheduleSlotData):
    pass


class ScheduleSlotUpdate(ScheduleSlotData):
    pass


class ScheduleWeekSlotData(ScheduleSlotData):
    id: int | None = Field(default=None, ge=1)
    teacher_id: int | None = Field(default=None, ge=1)
    subject_id: int | None = Field(default=None, ge=1)


class ScheduleWeekUpdate(BaseModel):
    slots: list[ScheduleWeekSlotData] = Field(max_length=120)

    @model_validator(mode="after")
    def validate_special_school_slots(self):
        for slot in self.slots:
            if slot.slot_type not in {"LESSON", "FREE"}:
                raise ValueError(
                    "Jadwal kelas hanya menerima slot Pelajaran atau Kosong."
                )
            if slot.jp_number is None:
                raise ValueError("Setiap slot kelas wajib memiliki nomor JP.")
            if slot.slot_order != slot.jp_number:
                raise ValueError("Urutan slot harus sama dengan nomor JP.")
            if slot.jp_number is not None:
                expected = SCHOOL_JP_TIMES[slot.jp_number]
                if (slot.start_time, slot.end_time) != expected:
                    raise ValueError(
                        f"{slot.day_of_week} JP {slot.jp_number} wajib pukul "
                        f"{expected[0]}-{expected[1]}."
                    )
            if slot.day_of_week == "Monday" and slot.jp_number == 1:
                raise ValueError("Senin JP 1 dicadangkan untuk Apel sistem.")
            if slot.day_of_week == "Friday" and slot.jp_number in (1, 2):
                raise ValueError("Jumat JP 1-2 dicadangkan untuk Kokurikuler sistem.")
        return self


class ScheduleTeacherResponse(BaseModel):
    slot_id: int
    teacher_id: int
    teacher_name: str
    username: str


class ScheduleSlotResponse(BaseModel):
    """Read model deliberately tolerant of legacy schedule rows.

    New writes are validated by ScheduleSlotData/ScheduleWeekUpdate. Reads must
    still expose historical rows so an administrator can repair them in the UI.
    """
    id: int
    class_id: int
    day_of_week: str
    slot_order: int
    jp_number: int | None
    start_time: str
    end_time: str
    slot_type: str

    model_config = ConfigDict(from_attributes=True)


class SubjectCreate(BaseModel):
    name: str = Field(min_length=2, max_length=100)


class SubjectUpdate(BaseModel):
    name: str = Field(min_length=2, max_length=100)


class SubjectResponse(BaseModel):
    id: int
    name: str

    model_config = ConfigDict(from_attributes=True)


class ScheduleSubjectResponse(BaseModel):
    slot_id: int
    subject_id: int
    subject_name: str


class ClassRosterSizeUpdate(BaseModel):
    roster_size: int = Field(ge=1, le=60)


class ClassRosterNumberResponse(BaseModel):
    id: int
    class_id: int
    attendance_number: int
    is_active: bool

    model_config = ConfigDict(from_attributes=True)


class ClassAttendanceBatchItem(BaseModel):
    attendance_number: int = Field(ge=1, le=60)
    attendance_status: Literal["PRESENT", "SICK", "PERMITTED", "DISPENSED", "ABSENT"]


class ClassAttendanceBatchCreate(BaseModel):
    slot_id: int = Field(ge=1)
    teacher_id: int = Field(ge=1)
    confirmed: bool = False
    records: list[ClassAttendanceBatchItem] = Field(default_factory=list, max_length=60)

    @model_validator(mode="after")
    def validate_unique_numbers(self):
        numbers = [item.attendance_number for item in self.records]
        if len(numbers) != len(set(numbers)):
            raise ValueError("Nomor absen tidak boleh duplikat dalam satu pengiriman.")
        return self


class ClassAttendanceSessionBatchCreate(BaseModel):
    confirmed: bool = False
    records: list[ClassAttendanceBatchItem] = Field(default_factory=list, max_length=60)

    @model_validator(mode="after")
    def validate_unique_numbers(self):
        numbers = [item.attendance_number for item in self.records]
        if len(numbers) != len(set(numbers)):
            raise ValueError("Nomor absen tidak boleh duplikat dalam satu pengiriman.")
        return self


class ClassJournalEntryItem(BaseModel):
    slot_id: int = Field(ge=1)
    material: str = Field(min_length=3, max_length=1000)
    actual_start_time: str | None = Field(default=None, pattern=r"^([01][0-9]|2[0-3]):[0-5][0-9]$")
    actual_end_time: str | None = Field(default=None, pattern=r"^([01][0-9]|2[0-3]):[0-5][0-9]$")

    @model_validator(mode="after")
    def validate_actual_times(self):
        if (self.actual_start_time is None) != (self.actual_end_time is None):
            raise ValueError("Jam mulai dan selesai harus diisi berpasangan.")
        if self.actual_start_time and self.actual_end_time:
            if datetime.strptime(self.actual_end_time, "%H:%M") <= datetime.strptime(self.actual_start_time, "%H:%M"):
                raise ValueError("Jam selesai harus setelah jam mulai.")
        return self


class ClassJournalEntryBatchCreate(BaseModel):
    entries: list[ClassJournalEntryItem] = Field(min_length=1, max_length=11)

    @model_validator(mode="after")
    def validate_unique_slots(self):
        slot_ids = [item.slot_id for item in self.entries]
        if len(slot_ids) != len(set(slot_ids)):
            raise ValueError("JP yang sama tidak boleh dikirim lebih dari sekali.")
        return self


class ClassAttendanceRecordResponse(BaseModel):
    id: int
    session_id: int
    slot_id: int
    class_id: int
    attendance_number: int
    jp_number: int
    teacher_id: int
    teacher_name: str
    attendance_status: Literal["PRESENT", "SICK", "PERMITTED", "DISPENSED", "ABSENT"]
    recorded_at: datetime


class ClassAttendanceRecordUpdate(BaseModel):
    attendance_status: Literal["PRESENT", "SICK", "PERMITTED", "DISPENSED", "ABSENT"]


class StudentCreate(BaseModel):
    nis: str = Field(min_length=1, max_length=20)
    full_name: str = Field(min_length=2, max_length=100)
    class_id: int = Field(ge=1)


class StudentUpdate(BaseModel):
    nis: str = Field(min_length=1, max_length=20)
    full_name: str = Field(min_length=2, max_length=100)
    class_id: int = Field(ge=1)


class StudentResponse(BaseModel):
    id: int
    nis: str
    full_name: str
    class_id: int
    is_active: bool

    model_config = ConfigDict(from_attributes=True)


class TeacherCreate(BaseModel):
    user_id: int = Field(ge=1)
    nip: str | None = Field(default=None, max_length=30)


class TeacherUpdate(BaseModel):
    nip: str | None = Field(default=None, max_length=30)


class TeacherResponse(BaseModel):
    id: int
    user_id: int
    username: str
    full_name: str
    nip: str | None
    is_active: bool


class ClassOfficerPeriodCreate(BaseModel):
    user_id: int = Field(ge=1)
    start_date: date
    end_date: date | None = None

    @model_validator(mode="after")
    def validate_period(self):
        if self.end_date is not None and self.end_date < self.start_date:
            raise ValueError("Tanggal akhir tidak boleh sebelum tanggal mulai.")
        return self


class ClassOfficerPeriodResponse(BaseModel):
    id: int
    class_id: int
    class_name: str
    user_id: int
    username: str
    full_name: str
    start_date: date
    end_date: date | None


class DailyJournalCreate(BaseModel):
    class_id: int = Field(ge=1)
    journal_date: date
    officer_user_id: int = Field(ge=1)


class DailyJournalResponse(BaseModel):
    id: int
    class_id: int
    journal_date: date
    officer_user_id: int
    status: Literal["DRAFT", "SUBMITTED", "UNDER_REVIEW", "REVISION_REQUIRED", "RESUBMITTED", "APPROVED", "REJECTED"]
    submitted_at: datetime | None = None
    is_late: bool = False

    model_config = ConfigDict(from_attributes=True)


class DailyCutoffReportResponse(BaseModel):
    report_date: date
    generated_at: datetime
    total_classes: int
    submitted_count: int
    late_count: int
    missing_classes: list[str]
    status_counts: dict[str, int]
    classes: list[dict]


class TeacherCurrentSessionCreate(BaseModel):
    slot_id: int = Field(ge=1)
    material: str = Field(min_length=3, max_length=1000)
    actual_start_time: str | None = Field(default=None, pattern=r"^([01][0-9]|2[0-3]):[0-5][0-9]$")
    actual_end_time: str | None = Field(default=None, pattern=r"^([01][0-9]|2[0-3]):[0-5][0-9]$")


class JournalSessionCreate(BaseModel):
    slot_ids: list[int] = Field(min_length=1)
    teacher_id: int = Field(ge=1)
    material: str = Field(min_length=3, max_length=1000)
    actual_start_time: str = Field(pattern=r"^([01][0-9]|2[0-3]):[0-5][0-9]$")
    actual_end_time: str = Field(pattern=r"^([01][0-9]|2[0-3]):[0-5][0-9]$")

    @model_validator(mode="after")
    def validate_actual_time(self):
        start = datetime.strptime(self.actual_start_time, "%H:%M")
        end = datetime.strptime(self.actual_end_time, "%H:%M")
        if end <= start:
            raise ValueError("Waktu selesai harus setelah waktu mulai.")
        if len(set(self.slot_ids)) != len(self.slot_ids):
            raise ValueError("JP yang sama tidak boleh dipilih lebih dari sekali.")
        return self


class JournalSessionResponse(BaseModel):
    id: int
    journal_id: int
    subject_id: int
    subject_name: str
    teacher_id: int
    teacher_name: str
    slot_ids: list[int]
    jp_numbers: list[int]
    material: str
    actual_start_time: str
    actual_end_time: str


class AttendanceCreate(BaseModel):
    slot_id: int = Field(ge=1)
    student_id: int = Field(ge=1)
    teacher_id: int = Field(ge=1)
    attendance_status: Literal["PRESENT", "SICK", "PERMITTED", "ABSENT"]


class AttendanceResponse(BaseModel):
    id: int
    session_id: int
    slot_id: int
    jp_number: int
    student_id: int
    student_name: str
    teacher_id: int
    teacher_name: str
    attendance_status: Literal["PRESENT", "SICK", "PERMITTED", "ABSENT"]
    recorded_at: datetime


class AttendanceBatchItem(BaseModel):
    student_id: int = Field(ge=1)
    attendance_status: Literal["PRESENT", "SICK", "PERMITTED", "ABSENT"]


class AttendanceBatchCreate(BaseModel):
    slot_id: int = Field(ge=1)
    teacher_id: int = Field(ge=1)
    records: list[AttendanceBatchItem] = Field(min_length=1)

    @model_validator(mode="after")
    def validate_unique_students(self):
        student_ids = [item.student_id for item in self.records]
        if len(student_ids) != len(set(student_ids)):
            raise ValueError("Siswa yang sama tidak boleh dikirim lebih dari sekali.")
        return self


class AttendanceCompletenessResponse(BaseModel):
    session_id: int
    slot_id: int
    jp_number: int
    total_students: int
    recorded_count: int
    missing_count: int
    missing_students: list[dict]


class JournalSubmitRequest(BaseModel):
    officer_user_id: int = Field(ge=1)


class JournalReviewCreate(BaseModel):
    reviewer_user_id: int = Field(ge=1)
    decision: Literal["APPROVE", "REQUEST_REVISION"]
    notes: str | None = Field(default=None, max_length=1000)

    @model_validator(mode="after")
    def validate_notes(self):
        if self.decision == "REQUEST_REVISION" and not (self.notes or "").strip():
            raise ValueError("Catatan wajib diisi untuk revisi.")
        return self


class JournalReviewResponse(BaseModel):
    id: int
    journal_id: int
    reviewer_user_id: int
    reviewer_name: str
    decision: Literal["APPROVE", "REQUEST_REVISION", "REJECT"]
    notes: str | None
    reviewed_at: datetime


class JournalRevisionStart(BaseModel):
    officer_user_id: int = Field(ge=1)


class JournalSessionUpdate(BaseModel):
    material: str = Field(min_length=3, max_length=1000)
    actual_start_time: str = Field(pattern=r"^([01][0-9]|2[0-3]):[0-5][0-9]$")
    actual_end_time: str = Field(pattern=r"^([01][0-9]|2[0-3]):[0-5][0-9]$")

    @model_validator(mode="after")
    def validate_actual_time(self):
        if datetime.strptime(self.actual_end_time, "%H:%M") <= datetime.strptime(self.actual_start_time, "%H:%M"):
            raise ValueError("Waktu selesai harus setelah waktu mulai.")
        return self


class AttendanceUpdate(BaseModel):
    teacher_id: int = Field(ge=1)
    attendance_status: Literal["PRESENT", "SICK", "PERMITTED", "ABSENT"]


class DutyRosterCreate(BaseModel):
    duty_date: date
    teacher_user_id: int = Field(ge=1)
    assigned_by_user_id: int = Field(ge=1)


class DutyRosterResponse(BaseModel):
    id: int
    duty_date: date
    teacher_user_id: int
    teacher_name: str
    username: str
    assigned_by_user_id: int


class DailyDashboardResponse(BaseModel):
    report_date: date
    total_classes: int
    total_journals: int
    status_counts: dict[str, int]
    missing_classes: list[str]


class ClassDashboardSessionResponse(BaseModel):
    session_id: int
    subject_name: str
    teacher_id: int
    teacher_name: str
    jp_numbers: list[int]
    material: str
    actual_start_time: str
    actual_end_time: str
    attendance_counts: dict[str, int]


class ClassDashboardReviewResponse(BaseModel):
    decision: str
    reviewer_name: str
    notes: str | None
    reviewed_at: datetime


class ClassDashboardResponse(BaseModel):
    report_date: date
    class_id: int
    class_name: str
    journal_id: int | None
    journal_status: str
    total_sessions: int
    attendance_counts: dict[str, int]
    sessions: list[ClassDashboardSessionResponse]
    reviews: list[ClassDashboardReviewResponse]


class NotificationResponse(BaseModel):
    id: int
    recipient_user_id: int
    journal_id: int
    notification_type: Literal[
        "JOURNAL_SUBMITTED", "JOURNAL_RESUBMITTED",
        "REVISION_REQUESTED", "JOURNAL_APPROVED", "JOURNAL_REJECTED",
    ]
    title: str
    message: str
    is_read: bool
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)



class AdminBootstrap(BaseModel):
    username: str = Field(min_length=3, max_length=50)
    full_name: str = Field(min_length=2, max_length=100)
    password: str = Field(min_length=8, max_length=128)


class LoginRequest(BaseModel):
    username: str = Field(min_length=2, max_length=50, description="Username admin, nama kelas, atau kode guru")
    password: str = Field(min_length=1, max_length=128)


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int
    user: UserResponse


class ChangePasswordRequest(BaseModel):
    old_password: str = Field(min_length=1, max_length=128)
    new_password: str = Field(min_length=8, max_length=128)


class SetPasswordRequest(BaseModel):
    password: str = Field(min_length=8, max_length=128)


class AuditLogResponse(BaseModel):
    id: int
    actor_user_id: int | None
    actor_name: str | None
    action: str
    target_type: str
    target_id: int
    details: str
    created_at: datetime



class DailyScheduleSlotResponse(BaseModel):
    slot_id: int
    slot_order: int
    jp_number: int | None
    start_time: str
    end_time: str
    slot_type: str
    subject_name: str | None
    scheduled_teacher_id: int | None
    scheduled_teacher_name: str | None
    session_id: int | None
    actual_teacher_id: int | None
    actual_teacher_name: str | None


class DailyScheduleResponse(BaseModel):
    class_id: int
    class_name: str
    schedule_date: date
    day_of_week: str
    journal_id: int | None
    journal_status: str
    slots: list[DailyScheduleSlotResponse]


class StudentAttendanceSummary(BaseModel):
    student_id: int
    nis: str
    full_name: str
    present: int
    sick: int
    permitted: int
    absent: int
    total: int


class AttendanceReportResponse(BaseModel):
    class_id: int
    class_name: str
    start_date: date
    end_date: date
    total_records: int
    status_counts: dict[str, int]
    students: list[StudentAttendanceSummary]
