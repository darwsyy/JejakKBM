import asyncio
import csv
import json
import logging
import re
from contextlib import asynccontextmanager
from datetime import date, datetime, time as clock_time, timedelta, timezone
from io import BytesIO, StringIO

from fastapi import Depends, FastAPI, HTTPException, Response, status
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.database import SessionLocal, get_db
from app.auth import (
    TOKEN_LIFETIME_SECONDS, create_access_token, get_current_user,
    hash_password, require_roles, verify_password,
)
from app.models import (
    AttendanceRecord, ClassAttendanceRecord, ClassRosterNumber, AuditLog, ClassOfficerAssignment, ClassOfficerPeriod, Classroom, DailyCutoffReport, DailyJournal, DutyRoster, JournalReview, JournalSession, JournalSessionSlot, Notification, ScheduleSlot, ScheduleTeacherAssignment, TeacherDailyConfirmation,
    ScheduleSubjectAssignment, Student, Subject, Teacher, User,
)
from app.schemas import (
    ClassDashboardResponse,
    ClassDashboardSessionResponse,
    ClassDashboardReviewResponse,
    NotificationResponse,
    DailyDashboardResponse,
    DailyCutoffReportResponse,
    ClassJournalEntryBatchCreate,
    ClassOfficerResponse,
    DailyJournalCreate,
    DailyJournalResponse,
    JournalSubmitRequest,
    JournalReviewCreate,
    JournalReviewResponse,
    DutyRosterCreate,
    DutyRosterResponse,
    JournalRevisionStart,
    JournalSessionUpdate,
    AttendanceUpdate,
    JournalSessionCreate,
    TeacherCurrentSessionCreate,
    JournalSessionResponse,
    AttendanceCreate,
    AttendanceResponse,
    AttendanceBatchCreate,
    AttendanceCompletenessResponse,
    ClassRosterSizeUpdate,
    ClassRosterNumberResponse,
    ClassAttendanceBatchCreate,
    ClassAttendanceSessionBatchCreate,
    ClassAttendanceRecordResponse,
    ClassAttendanceRecordUpdate,
    ClassOfficerPeriodCreate,
    ClassOfficerPeriodResponse,
    ClassroomCreate,
    ClassroomWithOfficerCreate,
    TeacherAccountCreate,
    ClassroomResponse,
    UserCreate,
    UserUpdate,
    UserResponse,
    ScheduleSlotCreate,
    ScheduleSlotResponse,
    ScheduleSlotUpdate,
    ScheduleWeekUpdate,
    ScheduleTeacherResponse,
    ScheduleSubjectResponse,
    SubjectCreate,
    SubjectUpdate,
    SubjectResponse,
    StudentCreate,
    StudentResponse,
    StudentUpdate,
    TeacherCreate,
    TeacherResponse,
    TeacherUpdate,
    AdminBootstrap,
    LoginRequest,
    TokenResponse,
    ChangePasswordRequest,
    SetPasswordRequest,
    AuditLogResponse,
    DailyScheduleResponse,
    DailyScheduleSlotResponse,
    AttendanceReportResponse,
    StudentAttendanceSummary,
)

SCHOOL_TIMEZONE = timezone(timedelta(hours=7), name="WIB")
DAILY_REPORT_CUTOFF = clock_time(17, 0)


def generate_daily_cutoff_report(db: Session, report_date: date) -> DailyCutoffReport:
    """Simpan snapshot idempoten kondisi seluruh jurnal pada cutoff harian."""
    existing = db.query(DailyCutoffReport).filter(
        DailyCutoffReport.report_date == report_date
    ).first()
    if existing is not None:
        return existing

    classrooms = db.query(Classroom).order_by(Classroom.name).all()
    journals = db.query(DailyJournal).filter(
        DailyJournal.journal_date == report_date
    ).all()
    journal_by_class = {journal.class_id: journal for journal in journals}
    statuses = [
        "DRAFT", "SUBMITTED", "UNDER_REVIEW", "REVISION_REQUIRED",
        "RESUBMITTED", "APPROVED",
    ]
    status_counts = {status_name: 0 for status_name in statuses}
    class_rows = []
    missing_classes = []
    submitted_count = 0
    late_count = 0

    for classroom in classrooms:
        journal = journal_by_class.get(classroom.id)
        journal_status = journal.status if journal else "MISSING"
        if journal_status in status_counts:
            status_counts[journal_status] += 1
        is_submitted = bool(journal and journal.status != "DRAFT")
        is_late = bool(journal and journal.is_late)
        if is_submitted:
            submitted_count += 1
        else:
            missing_classes.append(classroom.name)
        if is_late:
            late_count += 1
        class_rows.append({
            "class_id": classroom.id,
            "class_name": classroom.name,
            "journal_id": journal.id if journal else None,
            "journal_status": journal_status,
            "is_submitted": is_submitted,
            "is_late": is_late,
            "submitted_at": journal.submitted_at.isoformat() if journal and journal.submitted_at else None,
        })

    snapshot = {
        "missing_classes": missing_classes,
        "status_counts": status_counts,
        "classes": class_rows,
    }
    report = DailyCutoffReport(
        report_date=report_date,
        generated_at=datetime.now(SCHOOL_TIMEZONE).replace(tzinfo=None),
        total_classes=len(classrooms),
        submitted_count=submitted_count,
        late_count=late_count,
        snapshot_json=json.dumps(snapshot, ensure_ascii=False),
    )
    db.add(report)
    try:
        db.commit()
        db.refresh(report)
    except IntegrityError:
        db.rollback()
        report = db.query(DailyCutoffReport).filter(
            DailyCutoffReport.report_date == report_date
        ).first()
        if report is None:
            raise
    return report


async def daily_cutoff_scheduler():
    """Jalankan snapshot pukul 17.00 WIB; kejar snapshot hari ini saat startup terlambat."""
    while True:
        now = datetime.now(SCHOOL_TIMEZONE)
        cutoff = datetime.combine(now.date(), DAILY_REPORT_CUTOFF, tzinfo=SCHOOL_TIMEZONE)
        if now >= cutoff:
            db = SessionLocal()
            try:
                generate_daily_cutoff_report(db, now.date())
            except Exception:
                db.rollback()
                logging.exception("Gagal membuat snapshot laporan cutoff %s", now.date())
            finally:
                db.close()
            next_cutoff = datetime.combine(
                now.date() + timedelta(days=1),
                DAILY_REPORT_CUTOFF,
                tzinfo=SCHOOL_TIMEZONE,
            )
        else:
            next_cutoff = cutoff
        delay = max(1.0, min((next_cutoff - now).total_seconds(), 60.0))
        await asyncio.sleep(delay)


@asynccontextmanager
async def app_lifespan(application):
    scheduler_task = None
    # TestClient mengganti dependency database dengan DB sementara; scheduler
    # tidak boleh menyentuh database runtime selama pengujian.
    if get_db not in application.dependency_overrides:
        scheduler_task = asyncio.create_task(daily_cutoff_scheduler())
    try:
        yield
    finally:
        if scheduler_task is not None:
            scheduler_task.cancel()
            try:
                await scheduler_task
            except asyncio.CancelledError:
                pass


app = FastAPI(
    title="JejakKBM API",
    description="Backend API untuk sistem jurnal kegiatan belajar mengajar.",
    version="0.1.0",
    lifespan=app_lifespan,
)

@app.get("/health", tags=["Health"])
async def health_check() -> dict[str, str]:
    """Return the basic availability status of the API."""
    return {"status": "ok", "service": "jejak-kbm-api"}


def ensure_journal_access(db: Session, journal: DailyJournal, user: User) -> None:
    """Batasi jurnal ke admin, petugas kelas pemilik jurnal, guru pengajar, atau guru piket."""
    if user.role == "admin":
        return
    if user.role == "class_officer" and journal.officer_user_id == user.id:
        return
    if user.role == "teacher":
        teaches_journal = db.query(JournalSession.id).filter(
            JournalSession.journal_id == journal.id,
            JournalSession.teacher_id == user.id,
        ).first()
        is_duty_teacher = db.query(DutyRoster.id).filter(
            DutyRoster.duty_date == journal.journal_date,
            DutyRoster.teacher_user_id == user.id,
        ).first()
        if teaches_journal or is_duty_teacher:
            return
    raise HTTPException(status_code=403, detail="Anda tidak memiliki akses ke jurnal kelas ini.")


def ensure_session_access(
    db: Session, session: JournalSession, user: User
) -> DailyJournal:
    journal = db.query(DailyJournal).filter(
        DailyJournal.id == session.journal_id
    ).first()
    if journal is None:
        raise HTTPException(status_code=404, detail="Jurnal tidak ditemukan.")
    if user.role == "admin":
        return journal
    if user.role == "class_officer" and journal.officer_user_id == user.id:
        return journal
    if user.role == "teacher":
        is_session_teacher = session.teacher_id == user.id
        is_duty_teacher = db.query(DutyRoster.id).filter(
            DutyRoster.duty_date == journal.journal_date,
            DutyRoster.teacher_user_id == user.id,
        ).first()
        if is_session_teacher or is_duty_teacher:
            return journal
    raise HTTPException(status_code=403, detail="Anda tidak memiliki akses ke sesi pembelajaran ini.")


def ensure_class_roster_access(db: Session, class_id: int, user: User) -> None:
    if user.role == "admin":
        return

    today_wib = datetime.now(SCHOOL_TIMEZONE).date()
    if user.role == "class_officer":
        assignment = db.query(ClassOfficerPeriod.id).filter(
            ClassOfficerPeriod.class_id == class_id,
            ClassOfficerPeriod.user_id == user.id,
            ClassOfficerPeriod.start_date <= today_wib,
            (ClassOfficerPeriod.end_date.is_(None))
            | (ClassOfficerPeriod.end_date >= today_wib),
        ).first()
        if assignment:
            return
    elif user.role == "teacher":
        assignment = db.query(ScheduleTeacherAssignment.slot_id).join(
            ScheduleSlot, ScheduleSlot.id == ScheduleTeacherAssignment.slot_id
        ).filter(
            ScheduleSlot.class_id == class_id,
            ScheduleSlot.day_of_week == today_wib.strftime("%A"),
            ScheduleSlot.is_active.is_(True),
            ScheduleTeacherAssignment.teacher_id == user.id,
        ).first()
        if assignment:
            return
    raise HTTPException(status_code=403, detail="Anda tidak memiliki akses ke daftar nomor absen kelas.")


@app.post("/auth/bootstrap", response_model=UserResponse, status_code=201, tags=["Authentication"])
def bootstrap_admin(data: AdminBootstrap, db: Session = Depends(get_db)):
    """Membuat admin pertama saat database belum memiliki admin ber-password."""
    existing_admin = db.query(User).filter(
        User.role == "admin", User.password_hash.is_not(None)
    ).first()
    if existing_admin is not None:
        raise HTTPException(status_code=409, detail="Admin awal sudah dibuat.")

    user = db.query(User).filter(User.username == data.username).first()
    if user is not None:
        if user.role != "admin" or user.password_hash is not None:
            raise HTTPException(status_code=409, detail="Username sudah digunakan.")
        user.full_name = data.full_name.strip()
        user.password_hash = hash_password(data.password)
    else:
        user = User(
            username=data.username.strip(),
            full_name=data.full_name.strip(),
            role="admin",
            password_hash=hash_password(data.password),
        )
        db.add(user)

    try:
        db.commit()
        db.refresh(user)
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="Admin awal gagal dibuat.")
    return user


@app.post("/auth/login", response_model=TokenResponse, tags=["Authentication"])
def login(data: LoginRequest, db: Session = Depends(get_db)):
    identifier = data.username.strip()

    # Identitas guru menggunakan kode guru (Teacher.nip), bukan username internal.
    teacher_record = (
        db.query(Teacher, User)
        .join(User, User.id == Teacher.user_id)
        .filter(Teacher.nip == identifier)
        .first()
    )
    user = teacher_record[1] if teacher_record else None

    # Akun kelas masuk menggunakan nama kelas; relasi lama tetap dipakai sehingga
    # akun petugas yang sudah ada tidak perlu dihapus atau dibuat ulang.
    if user is None:
        user = (
            db.query(User)
            .join(ClassOfficerAssignment, ClassOfficerAssignment.user_id == User.id)
            .join(Classroom, Classroom.id == ClassOfficerAssignment.class_id)
            .filter(
                User.role == "class_officer",
                Classroom.name.ilike(identifier),
            )
            .first()
        )

    # Kompatibilitas sementara untuk akun guru lama yang belum memiliki profil
    # Teacher/kode guru. Akun guru yang sudah memiliki kode wajib login dengan kode.
    if user is None:
        legacy_user = db.query(User).filter(User.username == identifier).first()
        if legacy_user and legacy_user.role == "admin":
            user = legacy_user
        elif legacy_user and legacy_user.role == "teacher" and db.query(Teacher.id).filter(
            Teacher.user_id == legacy_user.id,
            Teacher.nip.is_not(None),
        ).first() is None:
            # Profil guru lama tanpa kode belum bisa memakai login berbasis kode.
            # Izinkan username lama sampai admin melengkapi kode guru.
            user = legacy_user
        elif legacy_user and legacy_user.role == "class_officer" and db.query(
            ClassOfficerAssignment.class_id
        ).filter(ClassOfficerAssignment.user_id == legacy_user.id).first() is None:
            # Akun petugas lama yang belum terhubung ke kelas tetap dapat masuk
            # sementara dengan username sampai admin menautkannya ke kelas.
            user = legacy_user

    if user is None or not user.is_active or not verify_password(data.password, user.password_hash):
        raise HTTPException(
            status_code=401,
            detail="Identitas atau password salah.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return TokenResponse(
        access_token=create_access_token(user.id, user.token_version),
        expires_in=TOKEN_LIFETIME_SECONDS,
        user=user,
    )


@app.get("/auth/me", response_model=UserResponse, tags=["Authentication"])
def get_me(current_user: User = Depends(get_current_user)):
    return current_user


@app.post("/auth/change-password", tags=["Authentication"])
def change_password(
    data: ChangePasswordRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if not verify_password(data.old_password, current_user.password_hash):
        raise HTTPException(status_code=400, detail="Password lama tidak sesuai.")
    current_user.password_hash = hash_password(data.new_password)
    current_user.token_version += 1
    db.commit()
    return {"message": "Password berhasil diubah. Semua token lama sudah tidak berlaku."}


@app.post("/auth/logout", tags=["Authentication"])
def logout(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    current_user.token_version += 1
    db.commit()
    return {"message": "Logout berhasil. Token ini sudah tidak berlaku."}


@app.put("/users/{user_id}/password", response_model=UserResponse, tags=["Users"], dependencies=[Depends(require_roles("admin"))])
def set_user_password(
    user_id: int,
    data: SetPasswordRequest,
    db: Session = Depends(get_db),
    admin: User = Depends(require_roles("admin")),
):
    user = db.query(User).filter(User.id == user_id).first()
    if user is None:
        raise HTTPException(status_code=404, detail="Pengguna tidak ditemukan.")
    user.password_hash = hash_password(data.password)
    user.token_version += 1
    db.commit()
    db.refresh(user)
    return user


def add_notification(
    db: Session,
    recipient_user_id: int,
    journal_id: int,
    notification_type: str,
    title: str,
    message: str,
):
    notification = Notification(
        recipient_user_id=recipient_user_id,
        journal_id=journal_id,
        notification_type=notification_type,
        title=title,
        message=message,
    )
    db.add(notification)
    return notification


def add_audit_log(
    db: Session,
    actor_user_id,
    action: str,
    target_type: str,
    target_id: int,
    details: str,
):
    try:
        actor_id = int(actor_user_id)
    except (TypeError, ValueError):
        actor_id = None
    if actor_id is not None and db.query(User.id).filter(User.id == actor_id).first() is None:
        actor_id = None
    db.add(AuditLog(
        actor_user_id=actor_id,
        action=action,
        target_type=target_type,
        target_id=target_id,
        details=details[:500],
    ))


@app.post(
    "/users",
    response_model=UserResponse,
    status_code=status.HTTP_201_CREATED,
    tags=["Users"],
    dependencies=[Depends(require_roles("admin"))])
def create_user(data: UserCreate, db: Session = Depends(get_db)):
    user = User(
        username=data.username,
        full_name=data.full_name,
        role=data.role,
    )
    db.add(user)

    try:
        db.commit()
        db.refresh(user)
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Username sudah digunakan.",
        )

    return user


@app.get("/users", response_model=list[UserResponse], tags=["Users"], dependencies=[Depends(require_roles("admin"))])
def get_users(db: Session = Depends(get_db)):
    return db.query(User).order_by(User.id).all()


@app.put(
    "/users/{user_id}",
    response_model=UserResponse,
    tags=["Users"],
    dependencies=[Depends(require_roles("admin"))],
)
def update_user(user_id: int, data: UserUpdate, db: Session = Depends(get_db)):
    user = db.query(User).filter(User.id == user_id).first()
    if user is None:
        raise HTTPException(status_code=404, detail="Pengguna tidak ditemukan.")
    user.full_name = data.full_name.strip()
    if len(user.full_name) < 2:
        raise HTTPException(status_code=422, detail="Nama lengkap minimal 2 karakter.")
    db.commit()
    db.refresh(user)
    return user


@app.delete(
    "/users/{user_id}",
    tags=["Users"],
)
def delete_user(
    user_id: int,
    db: Session = Depends(get_db),
    admin: User = Depends(require_roles("admin")),
):
    """Hapus akun yang belum memiliki keterkaitan dengan riwayat jurnal."""
    target = db.query(User).filter(User.id == user_id).first()
    if target is None:
        raise HTTPException(status_code=404, detail="Pengguna tidak ditemukan.")
    if isinstance(admin.id, int) and target.id == admin.id:
        raise HTTPException(status_code=400, detail="Admin tidak dapat menghapus akun yang sedang digunakan.")
    if target.role == "admin":
        active_admins = db.query(User).filter(
            User.role == "admin", User.is_active.is_(True)
        ).count()
        if target.is_active and active_admins <= 1:
            raise HTTPException(status_code=400, detail="Tidak dapat menghapus admin aktif terakhir.")

    historical_references = [
        ("jurnal harian", db.query(DailyJournal.id).filter(
            DailyJournal.officer_user_id == user_id
        ).count()),
        ("sesi pembelajaran", db.query(JournalSession.id).filter(
            JournalSession.teacher_id == user_id
        ).count()),
        ("rekap absensi kelas", db.query(ClassAttendanceRecord.id).filter(
            ClassAttendanceRecord.teacher_id == user_id
        ).count()),
        ("absensi siswa", db.query(AttendanceRecord.id).filter(
            AttendanceRecord.teacher_id == user_id
        ).count()),
        ("pemeriksaan jurnal", db.query(JournalReview.id).filter(
            JournalReview.reviewer_user_id == user_id
        ).count()),
    ]
    linked_history = [label for label, count in historical_references if count]
    if linked_history:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                "Akun tidak dapat dihapus karena masih tercatat dalam riwayat: "
                + ", ".join(linked_history)
                + ". Riwayat harus tetap utuh."
            ),
        )

    # Lepas relasi operasional yang bukan catatan historis.
    db.query(ClassOfficerAssignment).filter(
        ClassOfficerAssignment.user_id == user_id
    ).delete(synchronize_session=False)
    db.query(ClassOfficerPeriod).filter(
        ClassOfficerPeriod.user_id == user_id
    ).delete(synchronize_session=False)
    db.query(ScheduleTeacherAssignment).filter(
        ScheduleTeacherAssignment.teacher_id == user_id
    ).delete(synchronize_session=False)
    db.query(Teacher).filter(Teacher.user_id == user_id).delete(
        synchronize_session=False
    )
    db.query(DutyRoster).filter(
        (DutyRoster.teacher_user_id == user_id)
        | (DutyRoster.assigned_by_user_id == user_id)
    ).delete(synchronize_session=False)
    db.query(Notification).filter(
        Notification.recipient_user_id == user_id
    ).delete(synchronize_session=False)
    db.query(AuditLog).filter(
        AuditLog.actor_user_id == user_id
    ).update({AuditLog.actor_user_id: None}, synchronize_session=False)

    db.delete(target)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Akun masih terhubung dengan data lain dan belum dapat dihapus.",
        )
    return {"message": "Akun berhasil dihapus dari database.", "user_id": user_id}


def ensure_class_roster(db: Session, class_id: int, roster_size: int = 40):
    existing = {
        row.attendance_number: row
        for row in db.query(ClassRosterNumber).filter(
            ClassRosterNumber.class_id == class_id
        ).all()
    }
    for number in range(1, roster_size + 1):
        if number not in existing:
            db.add(ClassRosterNumber(class_id=class_id, attendance_number=number))
        else:
            existing[number].is_active = True
    for number, row in existing.items():
        if number > roster_size:
            row.is_active = False


@app.post(
    "/classes",
    response_model=ClassroomResponse,
    status_code=status.HTTP_201_CREATED,
    tags=["Classes"],
    dependencies=[Depends(require_roles("admin"))])
def create_classroom(data: ClassroomCreate, db: Session = Depends(get_db)):
    classroom = Classroom(
        name=data.name,
        academic_year=data.academic_year,
    )
    db.add(classroom)

    try:
        db.commit()
        db.refresh(classroom)
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Nama kelas sudah digunakan.",
        )

    return classroom


@app.post(
    "/classes/create-with-officer",
    status_code=status.HTTP_201_CREATED,
    tags=["Classes"],
    dependencies=[Depends(require_roles("admin"))],
)
def create_classroom_with_officer(
    data: ClassroomWithOfficerCreate,
    db: Session = Depends(get_db),
):
    """Membuat kelas dan satu akun petugasnya dalam satu transaksi."""
    slug = re.sub(r"[^a-z0-9]+", "_", data.name.lower()).strip("_")
    if not slug:
        raise HTTPException(status_code=422, detail="Nama kelas tidak menghasilkan username yang valid.")
    officer_username = f"petugas_{slug}"[:50]

    if db.query(User.id).filter(User.username == officer_username).first():
        raise HTTPException(
            status_code=409,
            detail=f"Username otomatis {officer_username} sudah digunakan. Periksa nama kelas.",
        )

    classroom = Classroom(
        name=data.name.strip(),
        academic_year=data.academic_year.strip(),
    )
    db.add(classroom)
    try:
        db.flush()
        officer = User(
            username=officer_username,
            full_name=classroom.name,
            role="class_officer",
            password_hash=hash_password(data.officer_password),
        )
        db.add(officer)
        db.flush()
        db.add(ClassOfficerAssignment(class_id=classroom.id, user_id=officer.id))
        db.add(ClassOfficerPeriod(
            class_id=classroom.id,
            user_id=officer.id,
            start_date=date.today(),
            end_date=None,
        ))
        ensure_class_roster(db, classroom.id, data.roster_size)
        db.commit()
        db.refresh(classroom)
        db.refresh(officer)
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=409,
            detail="Kelas atau username petugas sudah digunakan. Tidak ada data yang disimpan.",
        )

    return {
        "classroom": classroom,
        "officer": {
            "id": officer.id,
            "username": officer.username,
            "full_name": officer.full_name,
            "role": officer.role,
        },
        "message": "Kelas dan akun petugas berhasil dibuat.",
    }


@app.get("/classes", response_model=list[ClassroomResponse], tags=["Classes"], dependencies=[Depends(get_current_user)])
def get_classrooms(db: Session = Depends(get_db)):
    return db.query(Classroom).order_by(Classroom.id).all()


@app.get(
    "/classes/{class_id}/roster",
    response_model=list[ClassRosterNumberResponse],
    tags=["Class Roster"],
    dependencies=[Depends(get_current_user)],
)
def get_class_roster(
    class_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    classroom = db.query(Classroom).filter(Classroom.id == class_id).first()
    if classroom is None:
        raise HTTPException(status_code=404, detail="Kelas tidak ditemukan.")
    ensure_class_roster_access(db, class_id, current_user)
    rows = db.query(ClassRosterNumber).filter(
        ClassRosterNumber.class_id == class_id,
        ClassRosterNumber.is_active.is_(True),
    ).order_by(ClassRosterNumber.attendance_number).all()
    if not rows:
        ensure_class_roster(db, class_id, 40)
        db.commit()
        rows = db.query(ClassRosterNumber).filter(
            ClassRosterNumber.class_id == class_id,
            ClassRosterNumber.is_active.is_(True),
        ).order_by(ClassRosterNumber.attendance_number).all()
    return rows


@app.put(
    "/classes/{class_id}/roster",
    response_model=list[ClassRosterNumberResponse],
    tags=["Class Roster"],
    dependencies=[Depends(require_roles("admin"))],
)
def update_class_roster(
    class_id: int,
    data: ClassRosterSizeUpdate,
    db: Session = Depends(get_db),
):
    classroom = db.query(Classroom).filter(Classroom.id == class_id).first()
    if classroom is None:
        raise HTTPException(status_code=404, detail="Kelas tidak ditemukan.")
    ensure_class_roster(db, class_id, data.roster_size)
    db.commit()
    return db.query(ClassRosterNumber).filter(
        ClassRosterNumber.class_id == class_id,
        ClassRosterNumber.is_active.is_(True),
    ).order_by(ClassRosterNumber.attendance_number).all()


@app.put(
    "/classes/{class_id}/officer/{user_id}",
    response_model=ClassOfficerResponse,
    tags=["Class Officer"],
    dependencies=[Depends(require_roles("admin"))])
def assign_class_officer(
    class_id: int,
    user_id: int,
    db: Session = Depends(get_db),
):
    classroom = db.query(Classroom).filter(Classroom.id == class_id).first()
    if classroom is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Kelas tidak ditemukan.",
        )

    user = db.query(User).filter(User.id == user_id).first()
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Pengguna tidak ditemukan.",
        )

    if user.role != "class_officer":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Pengguna harus memiliki role class_officer.",
        )

    existing_class_assignment = (
        db.query(ClassOfficerAssignment)
        .filter(ClassOfficerAssignment.class_id == class_id)
        .first()
    )
    if existing_class_assignment is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Kelas sudah memiliki petugas jurnal utama.",
        )

    existing_user_assignment = (
        db.query(ClassOfficerAssignment)
        .filter(ClassOfficerAssignment.user_id == user_id)
        .first()
    )
    if existing_user_assignment is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Petugas sudah ditugaskan ke kelas lain.",
        )

    assignment = ClassOfficerAssignment(class_id=class_id, user_id=user_id)
    db.add(assignment)
    db.commit()

    return ClassOfficerResponse(
        class_id=classroom.id,
        class_name=classroom.name,
        user_id=user.id,
        username=user.username,
        full_name=user.full_name,
    )


@app.get(
    "/classes/{class_id}/officer",
    response_model=ClassOfficerResponse,
    tags=["Class Officer"],
    dependencies=[Depends(get_current_user)])
def get_class_officer(class_id: int, db: Session = Depends(get_db)):
    classroom = db.query(Classroom).filter(Classroom.id == class_id).first()
    if classroom is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Kelas tidak ditemukan.",
        )

    assignment = (
        db.query(ClassOfficerAssignment)
        .filter(ClassOfficerAssignment.class_id == class_id)
        .first()
    )
    if assignment is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Kelas belum memiliki petugas jurnal utama.",
        )

    user = db.query(User).filter(User.id == assignment.user_id).first()

    return ClassOfficerResponse(
        class_id=classroom.id,
        class_name=classroom.name,
        user_id=user.id,
        username=user.username,
        full_name=user.full_name,
    )


def check_schedule_overlap(
    db: Session,
    class_id: int,
    day_of_week: str,
    start_time: str,
    end_time: str,
    exclude_slot_id: int | None = None,
):
    query = db.query(ScheduleSlot).filter(
        ScheduleSlot.class_id == class_id,
        ScheduleSlot.day_of_week == day_of_week,
        ScheduleSlot.is_active.is_(True),
        ScheduleSlot.start_time < end_time,
        ScheduleSlot.end_time > start_time,
    )
    if exclude_slot_id is not None:
        query = query.filter(ScheduleSlot.id != exclude_slot_id)

    if query.first() is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Waktu jadwal bertabrakan dengan slot lain pada hari yang sama.",
        )


@app.post(
    "/classes/{class_id}/schedule-slots",
    response_model=ScheduleSlotResponse,
    status_code=status.HTTP_201_CREATED,
    tags=["Schedule"],
    dependencies=[Depends(require_roles("admin"))])
def create_schedule_slot(
    class_id: int,
    data: ScheduleSlotCreate,
    db: Session = Depends(get_db),
):
    classroom = db.query(Classroom).filter(Classroom.id == class_id).first()
    if classroom is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Kelas tidak ditemukan.",
        )

    check_schedule_overlap(
        db, class_id, data.day_of_week, data.start_time, data.end_time
    )
    slot = ScheduleSlot(class_id=class_id, **data.model_dump())
    db.add(slot)

    try:
        db.commit()
        db.refresh(slot)
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Urutan slot atau nomor JP pada hari tersebut sudah digunakan.",
        )

    return slot


@app.get(
    "/classes/{class_id}/schedule-slots",
    response_model=list[ScheduleSlotResponse],
    tags=["Schedule"],
    dependencies=[Depends(get_current_user)])
def get_schedule_slots(
    class_id: int,
    day: str | None = None,
    db: Session = Depends(get_db),
):
    classroom = db.query(Classroom).filter(Classroom.id == class_id).first()
    if classroom is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Kelas tidak ditemukan.",
        )

    query = db.query(ScheduleSlot).filter(
        ScheduleSlot.class_id == class_id,
        ScheduleSlot.is_active.is_(True),
    )
    if day is not None:
        valid_days = [
            "Monday", "Tuesday", "Wednesday", "Thursday",
            "Friday", "Saturday", "Sunday",
        ]
        if day not in valid_days:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Nama hari tidak valid.",
            )
        query = query.filter(ScheduleSlot.day_of_week == day)

    return query.order_by(
        ScheduleSlot.day_of_week,
        ScheduleSlot.slot_order,
    ).all()


@app.get(
    "/classes/{class_id}/schedule-week",
    tags=["Schedule"],
    dependencies=[Depends(get_current_user)],
)
def get_schedule_week(class_id: int, db: Session = Depends(get_db)):
    classroom = db.query(Classroom).filter(Classroom.id == class_id).first()
    if classroom is None:
        raise HTTPException(status_code=404, detail="Kelas tidak ditemukan.")

    slots = db.query(ScheduleSlot).filter(
        ScheduleSlot.class_id == class_id,
        ScheduleSlot.is_active.is_(True),
    ).order_by(ScheduleSlot.day_of_week, ScheduleSlot.slot_order).all()
    slot_ids = [slot.id for slot in slots]
    teacher_assignments = db.query(ScheduleTeacherAssignment).filter(
        ScheduleTeacherAssignment.slot_id.in_(slot_ids)
    ).all() if slot_ids else []
    subject_assignments = db.query(ScheduleSubjectAssignment).filter(
        ScheduleSubjectAssignment.slot_id.in_(slot_ids)
    ).all() if slot_ids else []
    teacher_ids = {item.teacher_id for item in teacher_assignments}
    subject_ids = {item.subject_id for item in subject_assignments}
    teachers = {
        item.id: item for item in db.query(User).filter(User.id.in_(teacher_ids)).all()
    } if teacher_ids else {}
    subjects = {
        item.id: item for item in db.query(Subject).filter(Subject.id.in_(subject_ids)).all()
    } if subject_ids else {}
    teacher_by_slot = {
        item.slot_id: teachers.get(item.teacher_id) for item in teacher_assignments
    }
    subject_by_slot = {
        item.slot_id: subjects.get(item.subject_id) for item in subject_assignments
    }

    return [
        {
            **ScheduleSlotResponse.model_validate(slot).model_dump(),
            "teacher_id": teacher_by_slot[slot.id].id
                if teacher_by_slot.get(slot.id) else None,
            "teacher_name": teacher_by_slot[slot.id].full_name
                if teacher_by_slot.get(slot.id) else None,
            "subject_id": subject_by_slot[slot.id].id
                if subject_by_slot.get(slot.id) else None,
            "subject_name": subject_by_slot[slot.id].name
                if subject_by_slot.get(slot.id) else None,
        }
        for slot in slots
    ]


@app.put(
    "/classes/{class_id}/schedule-week",
    tags=["Schedule"],
    dependencies=[Depends(require_roles("admin"))],
)
def save_schedule_week(
    class_id: int,
    data: ScheduleWeekUpdate,
    db: Session = Depends(get_db),
):
    classroom = db.query(Classroom).filter(Classroom.id == class_id).first()
    if classroom is None:
        raise HTTPException(status_code=404, detail="Kelas tidak ditemukan.")

    current_slots = db.query(ScheduleSlot).filter(
        ScheduleSlot.class_id == class_id,
        ScheduleSlot.is_active.is_(True),
    ).all()
    current_by_id = {slot.id: slot for slot in current_slots}
    submitted_ids = [item.id for item in data.slots if item.id is not None]
    if len(submitted_ids) != len(set(submitted_ids)):
        raise HTTPException(status_code=422, detail="ID slot dikirim lebih dari sekali.")
    if any(slot_id not in current_by_id for slot_id in submitted_ids):
        raise HTTPException(
            status_code=422,
            detail="Ada ID slot yang tidak terdaftar pada kelas ini.",
        )

    # Validasi seluruh minggu dilakukan sebelum menyentuh database.
    seen_order = set()
    seen_jp = set()
    by_day = {}
    for item in data.slots:
        order_key = (item.day_of_week, item.slot_order)
        if order_key in seen_order:
            raise HTTPException(
                status_code=409,
                detail=f"Urutan slot {item.slot_order} duplikat pada {item.day_of_week}.",
            )
        seen_order.add(order_key)
        if item.jp_number is not None:
            jp_key = (item.day_of_week, item.jp_number)
            if jp_key in seen_jp:
                raise HTTPException(
                    status_code=409,
                    detail=f"JP {item.jp_number} duplikat pada {item.day_of_week}.",
                )
            seen_jp.add(jp_key)
        by_day.setdefault(item.day_of_week, []).append(item)

    for day, day_slots in by_day.items():
        ordered = sorted(day_slots, key=lambda item: item.start_time)
        for previous, current in zip(ordered, ordered[1:]):
            if current.start_time < previous.end_time:
                raise HTTPException(
                    status_code=409,
                    detail=f"Jadwal {day} bertabrakan: "
                           f"{previous.start_time}-{previous.end_time} dan "
                           f"{current.start_time}-{current.end_time}.",
                )

    teacher_ids = {item.teacher_id for item in data.slots if item.teacher_id is not None}
    subject_ids = {item.subject_id for item in data.slots if item.subject_id is not None}
    teachers = {
        user.id: user for user in db.query(User).filter(User.id.in_(teacher_ids)).all()
    } if teacher_ids else {}
    subjects = {
        subject.id: subject
        for subject in db.query(Subject).filter(Subject.id.in_(subject_ids)).all()
    } if subject_ids else {}
    for item in data.slots:
        if item.slot_type != "LESSON" and (item.teacher_id or item.subject_id):
            raise HTTPException(
                status_code=400,
                detail="Guru dan mata pelajaran hanya dapat dipasang pada slot LESSON.",
            )
        if item.teacher_id is not None:
            teacher = teachers.get(item.teacher_id)
            if teacher is None or teacher.role != "teacher" or not teacher.is_active:
                raise HTTPException(status_code=400, detail="Guru harus merupakan akun guru aktif.")
        if item.subject_id is not None and item.subject_id not in subjects:
            raise HTTPException(status_code=404, detail="Mata pelajaran tidak ditemukan.")

    referenced_ids = {
        row.slot_id for row in db.query(JournalSessionSlot).filter(
            JournalSessionSlot.slot_id.in_(list(current_by_id))
        ).all()
    } if current_by_id else set()
    submitted_by_id = {item.id: item for item in data.slots if item.id is not None}

    for slot_id in referenced_ids:
        old_slot = current_by_id[slot_id]
        new_item = submitted_by_id.get(slot_id)
        if new_item is None:
            # Slot yang dihapus dari jadwal aktif tetap disimpan sebagai arsip
            # agar riwayat jurnal dan absensi tidak kehilangan relasi.
            continue
        old_teacher = db.query(ScheduleTeacherAssignment).filter(
            ScheduleTeacherAssignment.slot_id == slot_id
        ).first()
        old_subject = db.query(ScheduleSubjectAssignment).filter(
            ScheduleSubjectAssignment.slot_id == slot_id
        ).first()
        if any((
            old_slot.day_of_week != new_item.day_of_week,
            old_slot.slot_order != new_item.slot_order,
            old_slot.jp_number != new_item.jp_number,
            old_slot.start_time != new_item.start_time,
            old_slot.end_time != new_item.end_time,
            old_slot.slot_type != new_item.slot_type,
            (old_teacher.teacher_id if old_teacher else None) != new_item.teacher_id,
            (old_subject.subject_id if old_subject else None) != new_item.subject_id,
        )):
            raise HTTPException(
                status_code=409,
                detail=(
                    f"Slot ID {slot_id} sudah dipakai jurnal. Hapus slot itu "
                    "dari jadwal aktif lalu buat slot baru jika ingin memindahkannya."
                ),
            )

    try:
        # Slot yang sudah dipakai jurnal dinonaktifkan, bukan dihapus, supaya
        # foreign key riwayat tetap valid. Slot lain tetap dihapus permanen.
        removed_ids = set(current_by_id) - set(submitted_ids)
        archived_ids = removed_ids & referenced_ids
        deleted_ids = removed_ids - archived_ids
        for slot_id in archived_ids:
            current_by_id[slot_id].is_active = False
        for slot_id in deleted_ids:
            for model in (ScheduleTeacherAssignment, ScheduleSubjectAssignment):
                assignment = db.query(model).filter(model.slot_id == slot_id).first()
                if assignment:
                    db.delete(assignment)
            db.delete(current_by_id[slot_id])

        # Kosongkan sementara kunci unik agar pertukaran nomor JP/urutan antar-slot aman.
        for slot in current_slots:
            if slot.id in submitted_ids:
                slot.slot_order = -slot.id
                slot.jp_number = None
        db.flush()

        saved_slots = []
        for item in data.slots:
            values = item.model_dump(exclude={"id", "teacher_id", "subject_id"})
            if item.id is None:
                slot = ScheduleSlot(class_id=class_id, **values)
                db.add(slot)
                db.flush()
            else:
                slot = current_by_id[item.id]
                for field, value in values.items():
                    setattr(slot, field, value)
            saved_slots.append((slot, item))

        db.flush()
        for slot, item in saved_slots:
            for model, field_name, value in (
                (ScheduleTeacherAssignment, "teacher_id", item.teacher_id),
                (ScheduleSubjectAssignment, "subject_id", item.subject_id),
            ):
                assignment = db.query(model).filter(model.slot_id == slot.id).first()
                if value is None:
                    if assignment:
                        db.delete(assignment)
                elif assignment is None:
                    db.add(model(slot_id=slot.id, **{field_name: value}))
                else:
                    setattr(assignment, field_name, value)
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=409,
            detail="Penyimpanan jadwal gagal karena konflik data. Tidak ada perubahan yang disimpan.",
        )
    except Exception:
        db.rollback()
        raise

    return {
        "saved_slots": len(saved_slots),
        "deleted_slots": len(deleted_ids),
        "archived_slots": len(archived_ids),
    }


@app.put(
    "/schedule-slots/{slot_id}",
    response_model=ScheduleSlotResponse,
    tags=["Schedule"],
    dependencies=[Depends(require_roles("admin"))])
def update_schedule_slot(
    slot_id: int,
    data: ScheduleSlotUpdate,
    db: Session = Depends(get_db),
):
    slot = db.query(ScheduleSlot).filter(ScheduleSlot.id == slot_id).first()
    if slot is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Slot jadwal tidak ditemukan.",
        )

    check_schedule_overlap(
        db,
        slot.class_id,
        data.day_of_week,
        data.start_time,
        data.end_time,
        exclude_slot_id=slot_id,
    )

    for field, value in data.model_dump().items():
        setattr(slot, field, value)

    if slot.slot_type != "LESSON":
        assignment = db.query(ScheduleTeacherAssignment).filter(
            ScheduleTeacherAssignment.slot_id == slot_id
        ).first()
        if assignment is not None:
            db.delete(assignment)

        subject_assignment = db.query(ScheduleSubjectAssignment).filter(
            ScheduleSubjectAssignment.slot_id == slot_id
        ).first()
        if subject_assignment is not None:
            db.delete(subject_assignment)

    try:
        db.commit()
        db.refresh(slot)
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Urutan slot atau nomor JP pada hari tersebut sudah digunakan.",
        )

    return slot


@app.put(
    "/schedule-slots/{slot_id}/teacher/{teacher_id}",
    response_model=ScheduleTeacherResponse,
    tags=["Schedule"],
    dependencies=[Depends(require_roles("admin"))])
def assign_schedule_teacher(
    slot_id: int,
    teacher_id: int,
    db: Session = Depends(get_db),
):
    slot = db.query(ScheduleSlot).filter(ScheduleSlot.id == slot_id).first()
    if slot is None:
        raise HTTPException(status_code=404, detail="Slot jadwal tidak ditemukan.")
    if slot.slot_type != "LESSON":
        raise HTTPException(status_code=400, detail="Guru hanya dapat ditugaskan pada slot LESSON.")

    teacher = db.query(User).filter(User.id == teacher_id).first()
    if teacher is None:
        raise HTTPException(status_code=404, detail="Pengguna tidak ditemukan.")
    if teacher.role != "teacher" or not teacher.is_active:
        raise HTTPException(status_code=400, detail="Pengguna harus merupakan guru yang aktif.")

    assignment = db.query(ScheduleTeacherAssignment).filter(
        ScheduleTeacherAssignment.slot_id == slot_id
    ).first()
    if assignment is None:
        assignment = ScheduleTeacherAssignment(slot_id=slot_id, teacher_id=teacher_id)
        db.add(assignment)
    else:
        assignment.teacher_id = teacher_id

    db.commit()
    return ScheduleTeacherResponse(
        slot_id=slot_id,
        teacher_id=teacher.id,
        teacher_name=teacher.full_name,
        username=teacher.username,
    )


@app.get(
    "/schedule-slots/{slot_id}/teacher",
    response_model=ScheduleTeacherResponse,
    tags=["Schedule"],
    dependencies=[Depends(get_current_user)])
def get_schedule_teacher(slot_id: int, db: Session = Depends(get_db)):
    slot = db.query(ScheduleSlot).filter(ScheduleSlot.id == slot_id).first()
    if slot is None:
        raise HTTPException(status_code=404, detail="Slot jadwal tidak ditemukan.")

    assignment = db.query(ScheduleTeacherAssignment).filter(
        ScheduleTeacherAssignment.slot_id == slot_id
    ).first()
    if assignment is None:
        raise HTTPException(status_code=404, detail="Slot belum memiliki guru pengajar.")

    teacher = db.query(User).filter(User.id == assignment.teacher_id).first()
    return ScheduleTeacherResponse(
        slot_id=slot_id,
        teacher_id=teacher.id,
        teacher_name=teacher.full_name,
        username=teacher.username,
    )


@app.delete(
    "/schedule-slots/{slot_id}/teacher",
    status_code=status.HTTP_204_NO_CONTENT,
    tags=["Schedule"],
    dependencies=[Depends(require_roles("admin"))])
def remove_schedule_teacher(slot_id: int, db: Session = Depends(get_db)):
    slot = db.query(ScheduleSlot).filter(ScheduleSlot.id == slot_id).first()
    if slot is None:
        raise HTTPException(status_code=404, detail="Slot jadwal tidak ditemukan.")

    assignment = db.query(ScheduleTeacherAssignment).filter(
        ScheduleTeacherAssignment.slot_id == slot_id
    ).first()
    if assignment is None:
        raise HTTPException(status_code=404, detail="Slot belum memiliki guru pengajar.")

    db.delete(assignment)
    db.commit()


@app.delete(
    "/schedule-slots/{slot_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    tags=["Schedule"],
    dependencies=[Depends(require_roles("admin"))])
def delete_schedule_slot(slot_id: int, db: Session = Depends(get_db)):
    slot = db.query(ScheduleSlot).filter(ScheduleSlot.id == slot_id).first()
    if slot is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Slot jadwal tidak ditemukan.",
        )

    # Slot yang sudah dipakai sesi jurnal tidak boleh dihapus karena riwayatnya masih dirujuk.
    used_in_session = db.query(JournalSessionSlot).filter(
        JournalSessionSlot.slot_id == slot_id
    ).first()
    if used_in_session is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Slot sudah digunakan dalam riwayat jurnal dan tidak dapat dihapus.",
        )

    assignment = db.query(ScheduleTeacherAssignment).filter(
        ScheduleTeacherAssignment.slot_id == slot_id
    ).first()
    if assignment is not None:
        db.delete(assignment)

    subject_assignment = db.query(ScheduleSubjectAssignment).filter(
        ScheduleSubjectAssignment.slot_id == slot_id
    ).first()
    if subject_assignment is not None:
        db.delete(subject_assignment)

    db.delete(slot)
    db.commit()


@app.post(
    "/subjects",
    response_model=SubjectResponse,
    status_code=status.HTTP_201_CREATED,
    tags=["Subjects"],
    dependencies=[Depends(require_roles("admin"))])
def create_subject(data: SubjectCreate, db: Session = Depends(get_db)):
    subject = Subject(name=data.name.strip())
    if len(subject.name) < 2:
        raise HTTPException(status_code=422, detail="Nama mata pelajaran minimal 2 karakter.")

    db.add(subject)
    try:
        db.commit()
        db.refresh(subject)
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Mata pelajaran sudah terdaftar.",
        )
    return subject


@app.get("/subjects", response_model=list[SubjectResponse], tags=["Subjects"], dependencies=[Depends(get_current_user)])
def get_subjects(db: Session = Depends(get_db)):
    return db.query(Subject).order_by(Subject.name).all()


@app.put(
    "/subjects/{subject_id}",
    response_model=SubjectResponse,
    tags=["Subjects"],
    dependencies=[Depends(require_roles("admin"))],
)
def update_subject(
    subject_id: int,
    data: SubjectUpdate,
    db: Session = Depends(get_db),
):
    subject = db.query(Subject).filter(Subject.id == subject_id).first()
    if subject is None:
        raise HTTPException(status_code=404, detail="Mata pelajaran tidak ditemukan.")

    subject.name = data.name.strip()
    if len(subject.name) < 2:
        raise HTTPException(status_code=422, detail="Nama mata pelajaran minimal 2 karakter.")

    try:
        db.commit()
        db.refresh(subject)
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="Nama mata pelajaran sudah digunakan.")
    return subject


@app.put(
    "/schedule-slots/{slot_id}/subject/{subject_id}",
    response_model=ScheduleSubjectResponse,
    tags=["Schedule"],
    dependencies=[Depends(require_roles("admin"))])
def assign_schedule_subject(
    slot_id: int,
    subject_id: int,
    db: Session = Depends(get_db),
):
    slot = db.query(ScheduleSlot).filter(ScheduleSlot.id == slot_id).first()
    if slot is None:
        raise HTTPException(status_code=404, detail="Slot jadwal tidak ditemukan.")
    if slot.slot_type != "LESSON":
        raise HTTPException(status_code=400, detail="Mata pelajaran hanya dapat ditetapkan pada slot LESSON.")

    subject = db.query(Subject).filter(Subject.id == subject_id).first()
    if subject is None:
        raise HTTPException(status_code=404, detail="Mata pelajaran tidak ditemukan.")

    assignment = db.query(ScheduleSubjectAssignment).filter(
        ScheduleSubjectAssignment.slot_id == slot_id
    ).first()
    if assignment is None:
        assignment = ScheduleSubjectAssignment(slot_id=slot_id, subject_id=subject_id)
        db.add(assignment)
    else:
        assignment.subject_id = subject_id

    db.commit()
    return ScheduleSubjectResponse(
        slot_id=slot_id,
        subject_id=subject.id,
        subject_name=subject.name,
    )


@app.get(
    "/schedule-slots/{slot_id}/subject",
    response_model=ScheduleSubjectResponse,
    tags=["Schedule"],
    dependencies=[Depends(get_current_user)])
def get_schedule_subject(slot_id: int, db: Session = Depends(get_db)):
    slot = db.query(ScheduleSlot).filter(ScheduleSlot.id == slot_id).first()
    if slot is None:
        raise HTTPException(status_code=404, detail="Slot jadwal tidak ditemukan.")

    assignment = db.query(ScheduleSubjectAssignment).filter(
        ScheduleSubjectAssignment.slot_id == slot_id
    ).first()
    if assignment is None:
        raise HTTPException(status_code=404, detail="Slot belum memiliki mata pelajaran.")

    subject = db.query(Subject).filter(Subject.id == assignment.subject_id).first()
    return ScheduleSubjectResponse(
        slot_id=slot_id,
        subject_id=subject.id,
        subject_name=subject.name,
    )


@app.delete(
    "/schedule-slots/{slot_id}/subject",
    status_code=status.HTTP_204_NO_CONTENT,
    tags=["Schedule"],
    dependencies=[Depends(require_roles("admin"))])
def remove_schedule_subject(slot_id: int, db: Session = Depends(get_db)):
    slot = db.query(ScheduleSlot).filter(ScheduleSlot.id == slot_id).first()
    if slot is None:
        raise HTTPException(status_code=404, detail="Slot jadwal tidak ditemukan.")

    assignment = db.query(ScheduleSubjectAssignment).filter(
        ScheduleSubjectAssignment.slot_id == slot_id
    ).first()
    if assignment is None:
        raise HTTPException(status_code=404, detail="Slot belum memiliki mata pelajaran.")

    db.delete(assignment)
    db.commit()


@app.post(
    "/students",
    response_model=StudentResponse,
    status_code=status.HTTP_201_CREATED,
    tags=["Students"],
    dependencies=[Depends(require_roles("admin"))])
def create_student(data: StudentCreate, db: Session = Depends(get_db)):
    classroom = db.query(Classroom).filter(Classroom.id == data.class_id).first()
    if classroom is None:
        raise HTTPException(status_code=404, detail="Kelas tidak ditemukan.")

    student = Student(
        nis=data.nis.strip(),
        full_name=data.full_name.strip(),
        class_id=data.class_id,
    )
    if not student.nis or len(student.full_name) < 2:
        raise HTTPException(status_code=422, detail="NIS dan nama siswa tidak valid.")

    db.add(student)
    try:
        db.commit()
        db.refresh(student)
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="NIS sudah terdaftar.",
        )
    return student


@app.get("/students", response_model=list[StudentResponse], tags=["Students"], dependencies=[Depends(require_roles("admin"))])
def get_students(class_id: int | None = None, db: Session = Depends(get_db)):
    query = db.query(Student)
    if class_id is not None:
        classroom = db.query(Classroom).filter(Classroom.id == class_id).first()
        if classroom is None:
            raise HTTPException(status_code=404, detail="Kelas tidak ditemukan.")
        query = query.filter(Student.class_id == class_id)
    return query.order_by(Student.full_name).all()


@app.put(
    "/students/{student_id}",
    response_model=StudentResponse,
    tags=["Students"],
    dependencies=[Depends(require_roles("admin"))])
def update_student(
    student_id: int,
    data: StudentUpdate,
    db: Session = Depends(get_db),
):
    student = db.query(Student).filter(Student.id == student_id).first()
    if student is None:
        raise HTTPException(status_code=404, detail="Siswa tidak ditemukan.")

    classroom = db.query(Classroom).filter(Classroom.id == data.class_id).first()
    if classroom is None:
        raise HTTPException(status_code=404, detail="Kelas tidak ditemukan.")

    student.nis = data.nis.strip()
    student.full_name = data.full_name.strip()
    student.class_id = data.class_id
    if not student.nis or len(student.full_name) < 2:
        raise HTTPException(status_code=422, detail="NIS dan nama siswa tidak valid.")

    try:
        db.commit()
        db.refresh(student)
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="NIS sudah digunakan siswa lain.",
        )
    return student


@app.delete(
    "/students/{student_id}",
    response_model=StudentResponse,
    tags=["Students"],
    dependencies=[Depends(require_roles("admin"))])
def deactivate_student(student_id: int, db: Session = Depends(get_db)):
    student = db.query(Student).filter(Student.id == student_id).first()
    if student is None:
        raise HTTPException(status_code=404, detail="Siswa tidak ditemukan.")

    # Data tidak dihapus permanen agar aman untuk riwayat absensi nantinya.
    student.is_active = False
    db.commit()
    db.refresh(student)
    return student


@app.post(
    "/teachers/create-with-account",
    response_model=TeacherResponse,
    status_code=status.HTTP_201_CREATED,
    tags=["Teachers"],
    dependencies=[Depends(require_roles("admin"))],
)
def create_teacher_with_account(
    data: TeacherAccountCreate,
    db: Session = Depends(get_db),
):
    """Membuat akun guru dan data kode gurunya secara bersamaan."""
    user = User(
        username=data.username.strip(),
        full_name=data.full_name.strip(),
        role="teacher",
        password_hash=hash_password(data.password),
    )
    db.add(user)
    try:
        db.flush()
        teacher_code = data.teacher_code.strip()
        teacher = Teacher(user_id=user.id, nip=teacher_code)
        db.add(teacher)
        db.commit()
        db.refresh(user)
        db.refresh(teacher)
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=409,
            detail="Username atau kode guru sudah digunakan. Tidak ada akun yang dibuat.",
        )

    return TeacherResponse(
        id=teacher.id,
        user_id=user.id,
        username=user.username,
        full_name=user.full_name,
        nip=teacher.nip,
        is_active=teacher.is_active,
    )


@app.post(
    "/teachers",
    response_model=TeacherResponse,
    status_code=status.HTTP_201_CREATED,
    tags=["Teachers"],
    dependencies=[Depends(require_roles("admin"))])
def create_teacher(data: TeacherCreate, db: Session = Depends(get_db)):
    user = db.query(User).filter(User.id == data.user_id).first()
    if user is None:
        raise HTTPException(status_code=404, detail="Akun pengguna tidak ditemukan.")
    if user.role != "teacher":
        raise HTTPException(status_code=400, detail="Akun harus memiliki role teacher.")
    if not user.is_active:
        raise HTTPException(status_code=400, detail="Akun guru tidak aktif.")

    teacher = Teacher(user_id=data.user_id, nip=data.nip.strip() if data.nip else None)
    if teacher.nip == "":
        teacher.nip = None
    db.add(teacher)
    try:
        db.commit()
        db.refresh(teacher)
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Akun guru atau NIP sudah terdaftar.",
        )

    return TeacherResponse(
        id=teacher.id, user_id=user.id, username=user.username,
        full_name=user.full_name, nip=teacher.nip, is_active=teacher.is_active,
    )


@app.get("/teachers", response_model=list[TeacherResponse], tags=["Teachers"], dependencies=[Depends(require_roles("admin"))])
def get_teachers(db: Session = Depends(get_db)):
    records = db.query(Teacher, User).join(User, Teacher.user_id == User.id).order_by(User.full_name).all()
    return [
        TeacherResponse(
            id=teacher.id, user_id=user.id, username=user.username,
            full_name=user.full_name, nip=teacher.nip, is_active=teacher.is_active,
        )
        for teacher, user in records
    ]


@app.put(
    "/teachers/{teacher_id}",
    response_model=TeacherResponse,
    tags=["Teachers"],
    dependencies=[Depends(require_roles("admin"))])
def update_teacher(
    teacher_id: int,
    data: TeacherUpdate,
    db: Session = Depends(get_db),
):
    teacher = db.query(Teacher).filter(Teacher.id == teacher_id).first()
    if teacher is None:
        raise HTTPException(status_code=404, detail="Data guru tidak ditemukan.")

    user = db.query(User).filter(User.id == teacher.user_id).first()
    teacher.nip = data.nip.strip() if data.nip else None
    try:
        db.commit()
        db.refresh(teacher)
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="NIP sudah digunakan guru lain.")

    return TeacherResponse(
        id=teacher.id, user_id=user.id, username=user.username,
        full_name=user.full_name, nip=teacher.nip, is_active=teacher.is_active,
    )


@app.delete(
    "/teachers/{teacher_id}",
    response_model=TeacherResponse,
    tags=["Teachers"],
    dependencies=[Depends(require_roles("admin"))])
def deactivate_teacher(teacher_id: int, db: Session = Depends(get_db)):
    teacher = db.query(Teacher).filter(Teacher.id == teacher_id).first()
    if teacher is None:
        raise HTTPException(status_code=404, detail="Data guru tidak ditemukan.")

    teacher.is_active = False
    db.commit()
    db.refresh(teacher)
    user = db.query(User).filter(User.id == teacher.user_id).first()
    return TeacherResponse(
        id=teacher.id, user_id=user.id, username=user.username,
        full_name=user.full_name, nip=teacher.nip, is_active=teacher.is_active,
    )


@app.post(
    "/classes/{class_id}/officer-periods",
    response_model=ClassOfficerPeriodResponse,
    status_code=status.HTTP_201_CREATED,
    tags=["Class Officer"],
    dependencies=[Depends(require_roles("admin"))])
def create_class_officer_period(
    class_id: int,
    data: ClassOfficerPeriodCreate,
    db: Session = Depends(get_db),
):
    classroom = db.query(Classroom).filter(Classroom.id == class_id).first()
    if classroom is None:
        raise HTTPException(status_code=404, detail="Kelas tidak ditemukan.")

    user = db.query(User).filter(User.id == data.user_id).first()
    if user is None:
        raise HTTPException(status_code=404, detail="Pengguna tidak ditemukan.")
    if user.role != "class_officer":
        raise HTTPException(status_code=400, detail="Pengguna harus memiliki role class_officer.")
    if not user.is_active:
        raise HTTPException(status_code=400, detail="Akun petugas tidak aktif.")

    # Cek apakah tanggal penugasan bertabrakan dengan periode lama di kelas ini.
    existing_periods = db.query(ClassOfficerPeriod).filter(
        ClassOfficerPeriod.class_id == class_id
    ).all()
    for period in existing_periods:
        new_ends_after_old_starts = (
            data.end_date is None or period.start_date <= data.end_date
        )
        old_ends_after_new_starts = (
            period.end_date is None or period.end_date >= data.start_date
        )
        if new_ends_after_old_starts and old_ends_after_new_starts:
            raise HTTPException(
                status_code=409,
                detail="Periode petugas bertabrakan dengan penugasan yang sudah ada.",
            )

    assignment = ClassOfficerPeriod(
        class_id=class_id,
        user_id=data.user_id,
        start_date=data.start_date,
        end_date=data.end_date,
    )
    db.add(assignment)
    db.commit()
    db.refresh(assignment)

    return ClassOfficerPeriodResponse(
        id=assignment.id, class_id=classroom.id, class_name=classroom.name,
        user_id=user.id, username=user.username, full_name=user.full_name,
        start_date=assignment.start_date, end_date=assignment.end_date,
    )


@app.get(
    "/classes/{class_id}/officer-periods",
    response_model=list[ClassOfficerPeriodResponse],
    tags=["Class Officer"],
    dependencies=[Depends(require_roles("admin"))])
def get_class_officer_periods(class_id: int, db: Session = Depends(get_db)):
    classroom = db.query(Classroom).filter(Classroom.id == class_id).first()
    if classroom is None:
        raise HTTPException(status_code=404, detail="Kelas tidak ditemukan.")

    records = (
        db.query(ClassOfficerPeriod, User)
        .join(User, ClassOfficerPeriod.user_id == User.id)
        .filter(ClassOfficerPeriod.class_id == class_id)
        .order_by(ClassOfficerPeriod.start_date)
        .all()
    )
    return [
        ClassOfficerPeriodResponse(
            id=period.id, class_id=classroom.id, class_name=classroom.name,
            user_id=user.id, username=user.username, full_name=user.full_name,
            start_date=period.start_date, end_date=period.end_date,
        )
        for period, user in records
    ]


@app.get(
    "/classes/{class_id}/officer-current",
    response_model=ClassOfficerPeriodResponse,
    tags=["Class Officer"],
    dependencies=[Depends(get_current_user)])
def get_current_class_officer(
    class_id: int,
    on_date: date | None = None,
    db: Session = Depends(get_db),
):
    classroom = db.query(Classroom).filter(Classroom.id == class_id).first()
    if classroom is None:
        raise HTTPException(status_code=404, detail="Kelas tidak ditemukan.")

    selected_date = on_date or date.today()
    period = db.query(ClassOfficerPeriod).filter(
        ClassOfficerPeriod.class_id == class_id,
        ClassOfficerPeriod.start_date <= selected_date,
    ).filter(
        (ClassOfficerPeriod.end_date.is_(None))
        | (ClassOfficerPeriod.end_date >= selected_date)
    ).first()
    if period is None:
        raise HTTPException(status_code=404, detail="Tidak ada petugas untuk tanggal tersebut.")

    user = db.query(User).filter(User.id == period.user_id).first()
    return ClassOfficerPeriodResponse(
        id=period.id, class_id=classroom.id, class_name=classroom.name,
        user_id=user.id, username=user.username, full_name=user.full_name,
        start_date=period.start_date, end_date=period.end_date,
    )


@app.get(
    "/classes/{class_id}/daily-schedule",
    response_model=DailyScheduleResponse,
    tags=["Schedule"],
    dependencies=[Depends(get_current_user)],
)
def get_daily_schedule(
    class_id: int,
    on_date: date | None = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    selected_date = on_date or date.today()
    classroom = db.query(Classroom).filter(Classroom.id == class_id).first()
    if classroom is None:
        raise HTTPException(status_code=404, detail="Kelas tidak ditemukan.")

    journal = db.query(DailyJournal).filter(
        DailyJournal.class_id == class_id,
        DailyJournal.journal_date == selected_date,
    ).first()
    if journal is not None:
        ensure_journal_access(db, journal, current_user)
    elif current_user.role == "class_officer":
        assignment = db.query(ClassOfficerPeriod.id).filter(
            ClassOfficerPeriod.class_id == class_id,
            ClassOfficerPeriod.user_id == current_user.id,
            ClassOfficerPeriod.start_date <= selected_date,
            (ClassOfficerPeriod.end_date.is_(None))
            | (ClassOfficerPeriod.end_date >= selected_date),
        ).first()
        if assignment is None:
            raise HTTPException(status_code=403, detail="Anda tidak memiliki akses ke kelas ini.")
    elif current_user.role == "teacher":
        scheduled = db.query(ScheduleTeacherAssignment.slot_id).join(
            ScheduleSlot, ScheduleSlot.id == ScheduleTeacherAssignment.slot_id
        ).filter(
            ScheduleTeacherAssignment.teacher_id == current_user.id,
            ScheduleSlot.class_id == class_id,
            ScheduleSlot.day_of_week == selected_date.strftime("%A"),
            ScheduleSlot.is_active.is_(True),
        ).first()
        is_duty = db.query(DutyRoster.id).filter(
            DutyRoster.teacher_user_id == current_user.id,
            DutyRoster.duty_date == selected_date,
        ).first()
        if not scheduled and not is_duty:
            raise HTTPException(status_code=403, detail="Anda tidak memiliki akses ke kelas ini.")
    elif current_user.role != "admin":
        raise HTTPException(status_code=403, detail="Role tidak memiliki akses ke jadwal kelas.")

    day_name = selected_date.strftime("%A")
    slot_query = db.query(ScheduleSlot).filter(
        ScheduleSlot.class_id == class_id,
        ScheduleSlot.day_of_week == day_name,
    )
    # Tanggal yang sudah punya jurnal tetap menampilkan slot arsip agar
    # riwayat kelas tidak berubah setelah jadwal aktif diedit.
    if journal is None:
        slot_query = slot_query.filter(ScheduleSlot.is_active.is_(True))
    schedule_slots = slot_query.order_by(ScheduleSlot.slot_order).all()
    journal = db.query(DailyJournal).filter(
        DailyJournal.class_id == class_id,
        DailyJournal.journal_date == selected_date,
    ).first()

    results = []
    for slot in schedule_slots:
        subject_assignment = db.query(ScheduleSubjectAssignment).filter(
            ScheduleSubjectAssignment.slot_id == slot.id
        ).first()
        subject = (
            db.query(Subject).filter(Subject.id == subject_assignment.subject_id).first()
            if subject_assignment else None
        )

        teacher_assignment = db.query(ScheduleTeacherAssignment).filter(
            ScheduleTeacherAssignment.slot_id == slot.id
        ).first()
        scheduled_teacher = (
            db.query(User).filter(User.id == teacher_assignment.teacher_id).first()
            if teacher_assignment else None
        )

        session = None
        actual_teacher = None
        if journal is not None:
            session_link = db.query(JournalSessionSlot).join(
                JournalSession, JournalSession.id == JournalSessionSlot.session_id
            ).filter(
                JournalSession.journal_id == journal.id,
                JournalSessionSlot.slot_id == slot.id,
            ).first()
            if session_link is not None:
                session = db.query(JournalSession).filter(
                    JournalSession.id == session_link.session_id
                ).first()
                actual_teacher = db.query(User).filter(
                    User.id == session.teacher_id
                ).first()

        results.append(DailyScheduleSlotResponse(
            slot_id=slot.id,
            slot_order=slot.slot_order,
            jp_number=slot.jp_number,
            start_time=slot.start_time,
            end_time=slot.end_time,
            slot_type=slot.slot_type,
            subject_name=subject.name if subject else None,
            scheduled_teacher_id=scheduled_teacher.id if scheduled_teacher else None,
            scheduled_teacher_name=scheduled_teacher.full_name if scheduled_teacher else None,
            session_id=session.id if session else None,
            actual_teacher_id=actual_teacher.id if actual_teacher else None,
            actual_teacher_name=actual_teacher.full_name if actual_teacher else None,
        ))

    return DailyScheduleResponse(
        class_id=classroom.id,
        class_name=classroom.name,
        schedule_date=selected_date,
        day_of_week=day_name,
        journal_id=journal.id if journal else None,
        journal_status=journal.status if journal else "MISSING",
        slots=results,
    )


@app.get(
    "/teachers/me/daily-progress",
    tags=["Teacher Workflow"],
    dependencies=[Depends(require_roles("teacher"))],
)
def get_teacher_daily_progress(
    progress_date: date | None = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    selected_date = progress_date or datetime.now(SCHOOL_TIMEZONE).date()
    day_name = selected_date.strftime("%A")
    assignments = db.query(ScheduleTeacherAssignment, ScheduleSlot, Classroom).join(
        ScheduleSlot, ScheduleSlot.id == ScheduleTeacherAssignment.slot_id
    ).join(Classroom, Classroom.id == ScheduleSlot.class_id).filter(
        ScheduleTeacherAssignment.teacher_id == current_user.id,
        ScheduleSlot.day_of_week == day_name,
        ScheduleSlot.slot_type == "LESSON",
        ScheduleSlot.is_active.is_(True),
    ).order_by(ScheduleSlot.start_time, Classroom.name).all()

    roster_counts = {}
    tasks = []
    for _assignment, slot, classroom in assignments:
        subject_assignment = db.query(ScheduleSubjectAssignment).filter(
            ScheduleSubjectAssignment.slot_id == slot.id
        ).first()
        subject = db.query(Subject).filter(
            Subject.id == subject_assignment.subject_id
        ).first() if subject_assignment else None
        journal = db.query(DailyJournal).filter(
            DailyJournal.class_id == classroom.id,
            DailyJournal.journal_date == selected_date,
        ).first()
        link = db.query(JournalSessionSlot).join(
            JournalSession, JournalSession.id == JournalSessionSlot.session_id
        ).filter(
            JournalSession.journal_id == journal.id,
            JournalSessionSlot.slot_id == slot.id,
            JournalSession.teacher_id == current_user.id,
        ).first() if journal else None
        session = db.query(JournalSession).filter(
            JournalSession.id == link.session_id
        ).first() if link else None

        if classroom.id not in roster_counts:
            roster_counts[classroom.id] = db.query(ClassRosterNumber.id).filter(
                ClassRosterNumber.class_id == classroom.id,
                ClassRosterNumber.is_active.is_(True),
            ).count()

        complete = False
        if session:
            recorded = db.query(ClassAttendanceRecord.attendance_number).filter(
                ClassAttendanceRecord.session_id == session.id,
                ClassAttendanceRecord.slot_id == slot.id,
            ).count()
            complete = roster_counts[classroom.id] > 0 and recorded == roster_counts[classroom.id]
        material_saved = bool(session and session.material and session.material.strip())
        class_entry_log = None
        if session and journal:
            class_entry_log = db.query(AuditLog).filter(
                AuditLog.action == "SESSION_CREATED_BY_CLASS",
                AuditLog.target_type == "DailyJournal",
                AuditLog.target_id == journal.id,
                AuditLog.details.like(f"%JP {slot.jp_number};%"),
            ).first()
        material_source = (
            "CLASS_ACCOUNT" if class_entry_log else ("TEACHER" if session else None)
        )
        attendance_source = None
        if session and complete:
            attendance_log = db.query(AuditLog).filter(
                AuditLog.action == "CLASS_ATTENDANCE_CONFIRMED",
                AuditLog.target_type == "DailyJournal",
                AuditLog.target_id == journal.id,
                AuditLog.details.like(f"%JP {slot.jp_number}%"),
            ).first()
            if attendance_log is None:
                attendance_log = db.query(AuditLog).filter(
                    AuditLog.action == "COMBINED_CLASS_ATTENDANCE_CONFIRMED",
                    AuditLog.target_type == "JournalSession",
                    AuditLog.target_id == session.id,
                ).first()
            attendance_actor = db.query(User).filter(
                User.id == attendance_log.actor_user_id
            ).first() if attendance_log and attendance_log.actor_user_id else None
            attendance_source = (
                "CLASS_ACCOUNT" if attendance_actor and attendance_actor.role == "class_officer"
                else ("TEACHER" if attendance_log else None)
            )
        tasks.append({
            "class_id": classroom.id,
            "class_name": classroom.name,
            "subject_name": subject.name if subject else "Mapel belum ditentukan",
            "slot_id": slot.id,
            "slot_ids": [slot.id],
            "jp_number": slot.jp_number,
            "jp_numbers": [slot.jp_number],
            "start_time": slot.start_time,
            "end_time": slot.end_time,
            "session_id": session.id if session else None,
            "journal_id": journal.id if journal else None,
            "material": session.material if session else "",
            "material_source": material_source,
            "material_saved": material_saved,
            "attendance_source": attendance_source,
            "attendance_complete": complete,
            "status": (
                "COMPLETE" if material_saved and complete
                else ("MATERIAL_SAVED" if material_saved else "NOT_STARTED")
            ),
        })

    confirmation = db.query(TeacherDailyConfirmation).filter(
        TeacherDailyConfirmation.teacher_id == current_user.id,
        TeacherDailyConfirmation.confirmation_date == selected_date,
    ).first()
    complete_count = sum(1 for task in tasks if task["status"] == "COMPLETE")
    return {
        "progress_date": selected_date,
        "teacher_id": current_user.id,
        "total_tasks": len(tasks),
        "completed_tasks": complete_count,
        "all_complete": bool(tasks) and complete_count == len(tasks),
        "confirmed": confirmation is not None,
        "confirmed_at": confirmation.confirmed_at if confirmation else None,
        "tasks": tasks,
    }


@app.post(
    "/teachers/me/daily-confirmation",
    tags=["Teacher Workflow"],
    dependencies=[Depends(require_roles("teacher"))],
)
def confirm_teacher_daily_work(
    progress_date: date | None = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    selected_date = progress_date or datetime.now(SCHOOL_TIMEZONE).date()
    day_name = selected_date.strftime("%A")
    assignments = db.query(ScheduleTeacherAssignment, ScheduleSlot, Classroom).join(
        ScheduleSlot, ScheduleSlot.id == ScheduleTeacherAssignment.slot_id
    ).join(Classroom, Classroom.id == ScheduleSlot.class_id).filter(
        ScheduleTeacherAssignment.teacher_id == current_user.id,
        ScheduleSlot.day_of_week == day_name,
        ScheduleSlot.slot_type == "LESSON",
        ScheduleSlot.is_active.is_(True),
    ).all()
    if not assignments:
        raise HTTPException(status_code=409, detail="Tidak ada tugas mengajar terjadwal pada tanggal ini.")

    session_ids = set()
    incomplete = []
    for _assignment, slot, classroom in assignments:
        journal = db.query(DailyJournal).filter(
            DailyJournal.class_id == classroom.id,
            DailyJournal.journal_date == selected_date,
        ).first()
        link = db.query(JournalSessionSlot).join(
            JournalSession, JournalSession.id == JournalSessionSlot.session_id
        ).filter(
            JournalSession.journal_id == journal.id,
            JournalSessionSlot.slot_id == slot.id,
            JournalSession.teacher_id == current_user.id,
        ).first() if journal else None
        session = db.query(JournalSession).filter(
            JournalSession.id == link.session_id
        ).first() if link else None
        roster_count = db.query(ClassRosterNumber.id).filter(
            ClassRosterNumber.class_id == classroom.id,
            ClassRosterNumber.is_active.is_(True),
        ).count()
        recorded_count = db.query(ClassAttendanceRecord.id).filter(
            ClassAttendanceRecord.session_id == session.id,
            ClassAttendanceRecord.slot_id == slot.id,
        ).count() if session else 0
        if not session or not session.material.strip() or roster_count == 0 or recorded_count != roster_count:
            incomplete.append(f"{classroom.name} JP {slot.jp_number}")
        else:
            session_ids.add(session.id)

    if incomplete:
        raise HTTPException(
            status_code=409,
            detail="Masih ada tugas yang belum lengkap: " + ", ".join(incomplete),
        )

    existing = db.query(TeacherDailyConfirmation).filter(
        TeacherDailyConfirmation.teacher_id == current_user.id,
        TeacherDailyConfirmation.confirmation_date == selected_date,
    ).first()
    if existing:
        return {
            "confirmed": True,
            "confirmed_at": existing.confirmed_at,
            "session_ids": json.loads(existing.session_ids_json),
            "message": "Konfirmasi harian sebelumnya sudah tercatat.",
        }

    confirmation = TeacherDailyConfirmation(
        teacher_id=current_user.id,
        confirmation_date=selected_date,
        confirmed_at=datetime.now(SCHOOL_TIMEZONE).replace(tzinfo=None),
        session_ids_json=json.dumps(sorted(session_ids)),
    )
    db.add(confirmation)
    add_audit_log(
        db, current_user.id, "TEACHER_DAILY_WORK_CONFIRMED",
        "TeacherDailyConfirmation", current_user.id,
        f"Guru mengonfirmasi {len(session_ids)} sesi pada {selected_date}.",
    )
    try:
        db.commit()
        db.refresh(confirmation)
    except IntegrityError:
        db.rollback()
        confirmation = db.query(TeacherDailyConfirmation).filter(
            TeacherDailyConfirmation.teacher_id == current_user.id,
            TeacherDailyConfirmation.confirmation_date == selected_date,
        ).first()
    return {
        "confirmed": True,
        "confirmed_at": confirmation.confirmed_at,
        "session_ids": json.loads(confirmation.session_ids_json),
        "message": "Pekerjaan mengajar harian berhasil dikonfirmasi. Pengiriman jurnal akun kelas tetap terpisah.",
    }


@app.get(
    "/teachers/me/current-schedule",
    tags=["Schedule"],
    dependencies=[Depends(require_roles("teacher"))],
)
def get_teacher_current_schedule(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    now = datetime.now(SCHOOL_TIMEZONE)
    today = now.date()
    day_name = today.strftime("%A")
    assignments = db.query(ScheduleTeacherAssignment, ScheduleSlot, Classroom).join(
        ScheduleSlot, ScheduleSlot.id == ScheduleTeacherAssignment.slot_id
    ).join(
        Classroom, Classroom.id == ScheduleSlot.class_id
    ).filter(
        ScheduleTeacherAssignment.teacher_id == current_user.id,
        ScheduleSlot.day_of_week == day_name,
        ScheduleSlot.is_active.is_(True),
    ).order_by(ScheduleSlot.start_time, Classroom.name).all()

    slots = []
    for assignment, slot, classroom in assignments:
        subject_assignment = db.query(ScheduleSubjectAssignment).filter(
            ScheduleSubjectAssignment.slot_id == slot.id
        ).first()
        subject = db.query(Subject).filter(
            Subject.id == subject_assignment.subject_id
        ).first() if subject_assignment else None
        start = datetime.strptime(slot.start_time, "%H:%M").time()
        end = datetime.strptime(slot.end_time, "%H:%M").time()
        current_time = now.time().replace(tzinfo=None)
        state = "CURRENT" if start <= current_time < end else (
            "UPCOMING" if current_time < start else "FINISHED"
        )
        journal = db.query(DailyJournal).filter(
            DailyJournal.class_id == classroom.id,
            DailyJournal.journal_date == today,
        ).first()
        session_link = None
        if journal:
            session_link = db.query(JournalSessionSlot).join(
                JournalSession, JournalSession.id == JournalSessionSlot.session_id
            ).filter(
                JournalSession.journal_id == journal.id,
                JournalSessionSlot.slot_id == slot.id,
            ).first()
        session = db.query(JournalSession).filter(
            JournalSession.id == session_link.session_id
        ).first() if session_link else None
        slots.append({
            "slot_id": slot.id,
            "class_id": classroom.id,
            "class_name": classroom.name,
            "jp_number": slot.jp_number,
            "start_time": slot.start_time,
            "end_time": slot.end_time,
            "slot_type": slot.slot_type,
            "subject_name": subject.name if subject else None,
            "state": state,
            "journal_id": journal.id if journal else None,
            "journal_status": journal.status if journal else "MISSING",
            "session_id": session.id if session else None,
        })

    current_slot = next((item for item in slots if item["state"] == "CURRENT"), None)
    return {
        "timezone": "Asia/Jakarta (WIB)",
        "current_date": today,
        "current_time": now.strftime("%H:%M:%S"),
        "teacher_id": current_user.id,
        "teacher_name": current_user.full_name,
        "current_slot": current_slot,
        "today_slots": slots,
    }


@app.post(
    "/teachers/me/current-session",
    response_model=JournalSessionResponse,
    status_code=status.HTTP_201_CREATED,
    tags=["Journal Sessions"],
    dependencies=[Depends(require_roles("teacher"))],
)
def create_session_for_current_teacher_slot(
    data: TeacherCurrentSessionCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    if current_user.role != "teacher":
        raise HTTPException(status_code=403, detail="Fitur ini hanya untuk akun guru.")

    now = datetime.now(SCHOOL_TIMEZONE)
    slot = db.query(ScheduleSlot).filter(ScheduleSlot.id == data.slot_id).first()
    if slot is None or slot.slot_type != "LESSON" or slot.jp_number is None:
        raise HTTPException(status_code=404, detail="Slot pelajaran tidak ditemukan.")

    if slot.day_of_week != now.strftime("%A"):
        raise HTTPException(status_code=400, detail="Slot bukan bagian dari jadwal hari ini.")

    teacher_assignment = db.query(ScheduleTeacherAssignment).filter(
        ScheduleTeacherAssignment.slot_id == slot.id,
        ScheduleTeacherAssignment.teacher_id == current_user.id,
    ).first()
    if teacher_assignment is None:
        raise HTTPException(status_code=403, detail="Slot ini bukan jadwal mengajar akun Anda.")

    subject_assignment = db.query(ScheduleSubjectAssignment).filter(
        ScheduleSubjectAssignment.slot_id == slot.id
    ).first()
    if subject_assignment is None:
        raise HTTPException(status_code=400, detail="Mapel untuk JP ini belum diatur admin.")

    officer_period = db.query(ClassOfficerPeriod).filter(
        ClassOfficerPeriod.class_id == slot.class_id,
        ClassOfficerPeriod.start_date <= now.date(),
    ).filter(
        (ClassOfficerPeriod.end_date.is_(None))
        | (ClassOfficerPeriod.end_date >= now.date())
    ).first()
    if officer_period is None:
        raise HTTPException(status_code=409, detail="Kelas belum memiliki petugas kelas aktif untuk hari ini.")

    journal = db.query(DailyJournal).filter(
        DailyJournal.class_id == slot.class_id,
        DailyJournal.journal_date == now.date(),
    ).first()
    if journal is None:
        journal = DailyJournal(
            class_id=slot.class_id,
            journal_date=now.date(),
            officer_user_id=officer_period.user_id,
            status="DRAFT",
        )
        db.add(journal)
        db.flush()
        add_audit_log(db, current_user.id, "JOURNAL_AUTO_CREATED", "DailyJournal", journal.id, "Jurnal dibuat otomatis saat guru memulai sesi.")
        db.commit()
        db.refresh(journal)
    if journal.status != "DRAFT":
        raise HTTPException(status_code=409, detail="Jurnal hari ini tidak lagi berstatus DRAFT.")

    # Teacher workflow no longer asks for manual actual-time input. When the
    # client omits optional overrides, use the Admin-assigned timetable range.
    # Using "now" here breaks entry for a lesson JP after its scheduled end.
    start_time = data.actual_start_time or slot.start_time
    end_time = data.actual_end_time or slot.end_time
    session_data = JournalSessionCreate(
        slot_ids=[slot.id],
        teacher_id=current_user.id,
        material=data.material,
        actual_start_time=start_time,
        actual_end_time=end_time,
    )
    return create_journal_session(
        journal.id, session_data, db=db, current_user=current_user
    )


@app.post(
    "/journals",
    response_model=DailyJournalResponse,
    status_code=status.HTTP_201_CREATED,
    tags=["Daily Journals"],
    dependencies=[Depends(get_current_user)])
def create_daily_journal(
    data: DailyJournalCreate,
    response: Response,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    if current_user.id != data.officer_user_id:
        raise HTTPException(status_code=403, detail="Token login harus milik petugas kelas yang membuat jurnal.")
    # Satu kelas hanya memiliki satu jurnal untuk satu tanggal.
    existing = db.query(DailyJournal).filter(
        DailyJournal.class_id == data.class_id,
        DailyJournal.journal_date == data.journal_date,
    ).first()
    if existing is not None:
        if existing.officer_user_id != current_user.id:
            raise HTTPException(status_code=403, detail="Jurnal ini bukan milik petugas yang sedang login.")
        response.status_code = status.HTTP_200_OK
        return existing

    classroom = db.query(Classroom).filter(Classroom.id == data.class_id).first()
    if classroom is None:
        raise HTTPException(status_code=404, detail="Kelas tidak ditemukan.")

    officer = db.query(User).filter(User.id == data.officer_user_id).first()
    if officer is None:
        raise HTTPException(status_code=404, detail="Akun petugas tidak ditemukan.")
    if officer.role != "class_officer" or not officer.is_active:
        raise HTTPException(status_code=400, detail="Akun harus petugas kelas yang aktif.")

    assignment = db.query(ClassOfficerPeriod).filter(
        ClassOfficerPeriod.class_id == data.class_id,
        ClassOfficerPeriod.user_id == data.officer_user_id,
        ClassOfficerPeriod.start_date <= data.journal_date,
    ).filter(
        (ClassOfficerPeriod.end_date.is_(None))
        | (ClassOfficerPeriod.end_date >= data.journal_date)
    ).first()
    if assignment is None:
        raise HTTPException(
            status_code=403,
            detail="Akun ini bukan petugas jurnal kelas pada tanggal tersebut.",
        )

    journal = DailyJournal(
        class_id=data.class_id,
        journal_date=data.journal_date,
        officer_user_id=data.officer_user_id,
        status="DRAFT",
    )
    db.add(journal)
    try:
        db.flush()
        add_audit_log(db, current_user.id, "JOURNAL_CREATED", "DailyJournal", journal.id, "Jurnal harian dibuat.")
        db.commit()
        db.refresh(journal)
    except IntegrityError:
        db.rollback()
        # Melindungi dari dua request yang membuat jurnal bersamaan.
        journal = db.query(DailyJournal).filter(
            DailyJournal.class_id == data.class_id,
            DailyJournal.journal_date == data.journal_date,
        ).first()
        if journal is None:
            raise HTTPException(status_code=409, detail="Jurnal gagal dibuat.")
        response.status_code = status.HTTP_200_OK
    return journal


@app.get("/journals", response_model=list[DailyJournalResponse], tags=["Daily Journals"], dependencies=[Depends(get_current_user)])
def get_daily_journals(
    class_id: int | None = None,
    journal_date: date | None = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    query = db.query(DailyJournal)
    if current_user.role == "class_officer":
        query = query.filter(DailyJournal.officer_user_id == int(current_user.id))
    elif current_user.role == "teacher":
        taught_journal_ids = db.query(JournalSession.journal_id).filter(
            JournalSession.teacher_id == int(current_user.id)
        )
        duty_dates = db.query(DutyRoster.duty_date).filter(
            DutyRoster.teacher_user_id == int(current_user.id)
        )
        from sqlalchemy import or_
        query = query.filter(or_(
            DailyJournal.id.in_(taught_journal_ids),
            DailyJournal.journal_date.in_(duty_dates),
        ))
    elif current_user.role != "admin":
        raise HTTPException(status_code=403, detail="Role tidak memiliki akses ke jurnal.")
    if class_id is not None:
        query = query.filter(DailyJournal.class_id == class_id)
    if journal_date is not None:
        query = query.filter(DailyJournal.journal_date == journal_date)
    return query.order_by(DailyJournal.journal_date.desc(), DailyJournal.class_id).all()


@app.get("/dashboard/daily", response_model=DailyDashboardResponse, tags=["Dashboard"], dependencies=[Depends(get_current_user)])
def get_daily_dashboard(
    report_date: date | None = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles("admin")),
):
    selected_date = report_date or date.today()
    classrooms = db.query(Classroom).order_by(Classroom.name).all()
    journals = db.query(DailyJournal).filter(
        DailyJournal.journal_date == selected_date
    ).all()

    status_names = ["DRAFT", "SUBMITTED", "RESUBMITTED", "REVISION_REQUIRED", "APPROVED", "REJECTED"]
    status_counts = {name: 0 for name in status_names}
    submitted_class_ids = set()
    for journal in journals:
        if journal.status in status_counts:
            status_counts[journal.status] += 1
        submitted_class_ids.add(journal.class_id)

    missing_classes = [
        classroom.name for classroom in classrooms
        if classroom.id not in submitted_class_ids
    ]
    return DailyDashboardResponse(
        report_date=selected_date, total_classes=len(classrooms),
        total_journals=len(journals), status_counts=status_counts,
        missing_classes=missing_classes,
    )


@app.get(
    "/reports/daily-cutoff",
    response_model=DailyCutoffReportResponse,
    tags=["Reports"],
    dependencies=[Depends(require_roles("admin"))],
)
def get_daily_cutoff_report(
    report_date: date | None = None,
    db: Session = Depends(get_db),
):
    selected_date = report_date or datetime.now(SCHOOL_TIMEZONE).date()
    report = db.query(DailyCutoffReport).filter(
        DailyCutoffReport.report_date == selected_date
    ).first()
    now = datetime.now(SCHOOL_TIMEZONE)
    if (
        report is None
        and selected_date == now.date()
        and now.time().replace(tzinfo=None) >= DAILY_REPORT_CUTOFF
    ):
        report = generate_daily_cutoff_report(db, selected_date)
    if report is None:
        raise HTTPException(
            status_code=409,
            detail=(
                "Snapshot laporan belum tersedia. Snapshot harian dibuat otomatis "
                "pada pukul 17.00 WIB; tanggal historis yang tidak memiliki snapshot "
                "tidak dibuat ulang agar hasilnya tidak menyesatkan."
            ),
        )
    snapshot = json.loads(report.snapshot_json)
    return {
        "report_date": report.report_date,
        "generated_at": report.generated_at,
        "total_classes": report.total_classes,
        "submitted_count": report.submitted_count,
        "late_count": report.late_count,
        **snapshot,
    }


@app.get(
    "/journals/{journal_id}",
    response_model=DailyJournalResponse,
    tags=["Daily Journals"],
    dependencies=[Depends(get_current_user)])
def get_daily_journal(
    journal_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    journal = db.query(DailyJournal).filter(DailyJournal.id == journal_id).first()
    if journal is None:
        raise HTTPException(status_code=404, detail="Jurnal tidak ditemukan.")
    ensure_journal_access(db, journal, current_user)
    return journal


def build_journal_session_response(db: Session, session: JournalSession):
    subject = db.query(Subject).filter(Subject.id == session.subject_id).first()
    teacher = db.query(User).filter(User.id == session.teacher_id).first()
    links = db.query(JournalSessionSlot).filter(
        JournalSessionSlot.session_id == session.id
    ).all()
    slots = [
        db.query(ScheduleSlot).filter(ScheduleSlot.id == link.slot_id).first()
        for link in links
    ]
    slots.sort(key=lambda slot: slot.slot_order)
    return JournalSessionResponse(
        id=session.id,
        journal_id=session.journal_id,
        subject_id=subject.id,
        subject_name=subject.name,
        teacher_id=teacher.id,
        teacher_name=teacher.full_name,
        slot_ids=[slot.id for slot in slots],
        jp_numbers=[slot.jp_number for slot in slots],
        material=session.material,
        actual_start_time=session.actual_start_time,
        actual_end_time=session.actual_end_time,
    )


@app.post(
    "/journals/{journal_id}/sessions",
    response_model=JournalSessionResponse,
    status_code=status.HTTP_201_CREATED,
    tags=["Journal Sessions"],
    dependencies=[Depends(get_current_user)])
def create_journal_session(
    journal_id: int,
    data: JournalSessionCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    if current_user.id != data.teacher_id:
        raise HTTPException(status_code=403, detail="Token login harus milik guru yang mengisi sesi.")
    journal = db.query(DailyJournal).filter(DailyJournal.id == journal_id).first()
    if journal is None:
        raise HTTPException(status_code=404, detail="Jurnal tidak ditemukan.")
    if journal.status != "DRAFT":
        raise HTTPException(status_code=400, detail="Sesi hanya dapat ditambahkan saat jurnal berstatus DRAFT.")

    teacher = db.query(User).filter(User.id == data.teacher_id).first()
    if teacher is None:
        raise HTTPException(status_code=404, detail="Akun guru tidak ditemukan.")
    if teacher.role != "teacher" or not teacher.is_active:
        raise HTTPException(status_code=400, detail="Pengajar harus akun guru yang aktif.")

    slots = db.query(ScheduleSlot).filter(
        ScheduleSlot.id.in_(data.slot_ids),
        ScheduleSlot.class_id == journal.class_id,
        ScheduleSlot.day_of_week == journal.journal_date.strftime("%A"),
        ScheduleSlot.is_active.is_(True),
    ).all()
    if len(slots) != len(data.slot_ids):
        raise HTTPException(status_code=400, detail="Semua JP harus berasal dari jadwal kelas dan hari jurnal.")
    if any(slot.slot_type != "LESSON" or slot.jp_number is None for slot in slots):
        raise HTTPException(status_code=400, detail="Sesi hanya dapat menggunakan slot LESSON yang memiliki nomor JP.")

    slots.sort(key=lambda slot: slot.slot_order)
    for previous, current in zip(slots, slots[1:]):
        if current.slot_order != previous.slot_order + 1 or current.jp_number != previous.jp_number + 1:
            raise HTTPException(status_code=400, detail="JP harus berurutan dan tidak boleh melewati istirahat atau kegiatan lain.")

    subject_ids = set()
    for slot in slots:
        subject_assignment = db.query(ScheduleSubjectAssignment).filter(
            ScheduleSubjectAssignment.slot_id == slot.id
        ).first()
        teacher_assignment = db.query(ScheduleTeacherAssignment).filter(
            ScheduleTeacherAssignment.slot_id == slot.id
        ).first()
        if subject_assignment is None or teacher_assignment is None:
            raise HTTPException(status_code=400, detail="Setiap JP harus memiliki mata pelajaran dan guru pada jadwal.")
        subject_ids.add(subject_assignment.subject_id)
        if teacher_assignment.teacher_id != data.teacher_id:
            raise HTTPException(
                status_code=400,
                detail="Guru pengajar sesi harus sesuai dengan guru yang ditetapkan pada jadwal.",
            )

    if len(subject_ids) != 1:
        raise HTTPException(status_code=400, detail="JP yang digabung harus memiliki mata pelajaran yang sama.")

    for slot in slots:
        already_used = db.query(JournalSessionSlot).join(
            JournalSession, JournalSession.id == JournalSessionSlot.session_id
        ).filter(
            JournalSession.journal_id == journal_id,
            JournalSessionSlot.slot_id == slot.id,
        ).first()
        if already_used is not None:
            raise HTTPException(status_code=409, detail="JP ini sudah tercatat dalam sesi lain.")

    session = JournalSession(
        journal_id=journal_id,
        subject_id=next(iter(subject_ids)),
        teacher_id=data.teacher_id,
        material=data.material.strip(),
        actual_start_time=data.actual_start_time,
        actual_end_time=data.actual_end_time,
    )
    if not session.material:
        raise HTTPException(status_code=422, detail="Materi pembelajaran tidak boleh kosong.")
    db.add(session)
    db.flush()
    for slot in slots:
        db.add(JournalSessionSlot(session_id=session.id, slot_id=slot.id))
    add_audit_log(db, current_user.id, "SESSION_CREATED", "DailyJournal", journal.id, f"Sesi dibuat untuk {len(slots)} JP.")
    db.commit()
    db.refresh(session)
    return build_journal_session_response(db, session)


@app.get(
    "/journal-sessions/{session_id}",
    response_model=JournalSessionResponse,
    tags=["Journal Sessions"],
    dependencies=[Depends(get_current_user)],
)
def get_journal_session(
    session_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    session = db.query(JournalSession).filter(
        JournalSession.id == session_id
    ).first()
    if session is None:
        raise HTTPException(status_code=404, detail="Sesi pembelajaran tidak ditemukan.")
    journal = db.query(DailyJournal).filter(
        DailyJournal.id == session.journal_id
    ).first()
    ensure_journal_access(db, journal, current_user)
    return build_journal_session_response(db, session)


@app.post(
    "/journals/{journal_id}/class-sessions/batch",
    response_model=list[JournalSessionResponse],
    status_code=status.HTTP_201_CREATED,
    tags=["Journal Sessions"],
    dependencies=[Depends(require_roles("class_officer"))],
)
def create_class_journal_entries(
    journal_id: int,
    data: ClassJournalEntryBatchCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Akun kelas mengisi materi beberapa JP sekaligus; guru/mapel diambil dari jadwal."""
    journal = db.query(DailyJournal).filter(DailyJournal.id == journal_id).first()
    if journal is None:
        raise HTTPException(status_code=404, detail="Jurnal tidak ditemukan.")
    if journal.status != "DRAFT":
        raise HTTPException(status_code=409, detail="Jurnal sudah dikirim dan tidak dapat diubah.")
    if journal.officer_user_id != current_user.id:
        raise HTTPException(status_code=403, detail="Jurnal ini bukan milik akun kelas Anda.")

    officer_period = db.query(ClassOfficerPeriod).filter(
        ClassOfficerPeriod.class_id == journal.class_id,
        ClassOfficerPeriod.user_id == current_user.id,
        ClassOfficerPeriod.start_date <= journal.journal_date,
        (ClassOfficerPeriod.end_date.is_(None))
        | (ClassOfficerPeriod.end_date >= journal.journal_date),
    ).first()
    if officer_period is None:
        raise HTTPException(status_code=403, detail="Akun ini bukan petugas kelas pada tanggal jurnal.")

    prepared = []
    day_name = journal.journal_date.strftime("%A")
    for entry in data.entries:
        slot = db.query(ScheduleSlot).filter(
            ScheduleSlot.id == entry.slot_id,
            ScheduleSlot.class_id == journal.class_id,
            ScheduleSlot.day_of_week == day_name,
            ScheduleSlot.slot_type == "LESSON",
            ScheduleSlot.jp_number.is_not(None),
        ).first()
        if slot is None:
            raise HTTPException(status_code=400, detail="JP harus berasal dari jadwal pelajaran kelas pada tanggal jurnal.")

        existing = db.query(JournalSessionSlot).join(
            JournalSession, JournalSession.id == JournalSessionSlot.session_id
        ).filter(
            JournalSession.journal_id == journal.id,
            JournalSessionSlot.slot_id == slot.id,
        ).first()
        if existing is not None:
            raise HTTPException(
                status_code=409,
                detail=f"JP {slot.jp_number} sudah diisi dan terkunci oleh pengisi pertama.",
            )

        subject_assignment = db.query(ScheduleSubjectAssignment).filter(
            ScheduleSubjectAssignment.slot_id == slot.id
        ).first()
        teacher_assignment = db.query(ScheduleTeacherAssignment).filter(
            ScheduleTeacherAssignment.slot_id == slot.id
        ).first()
        if subject_assignment is None or teacher_assignment is None:
            raise HTTPException(
                status_code=400,
                detail=f"Mapel atau guru JP {slot.jp_number} belum diatur admin.",
            )
        teacher = db.query(User).filter(
            User.id == teacher_assignment.teacher_id,
            User.role == "teacher",
            User.is_active.is_(True),
        ).first()
        subject = db.query(Subject).filter(
            Subject.id == subject_assignment.subject_id
        ).first()
        if teacher is None or subject is None:
            raise HTTPException(status_code=400, detail=f"Data guru atau mapel JP {slot.jp_number} tidak valid.")

        start_time = entry.actual_start_time or slot.start_time
        end_time = entry.actual_end_time or slot.end_time
        if datetime.strptime(end_time, "%H:%M") <= datetime.strptime(start_time, "%H:%M"):
            raise HTTPException(status_code=400, detail=f"Waktu JP {slot.jp_number} tidak valid.")
        if (
            start_time < slot.start_time
            or end_time > slot.end_time
        ):
            raise HTTPException(
                status_code=400,
                detail=f"Waktu JP {slot.jp_number} tidak boleh melewati batas jadwal {slot.start_time}-{slot.end_time}.",
            )
        prepared.append((slot, subject, teacher, entry.material.strip(), start_time, end_time))

    created = []
    for slot, subject, teacher, material, start_time, end_time in prepared:
        session = JournalSession(
            journal_id=journal.id,
            subject_id=subject.id,
            teacher_id=teacher.id,
            material=material,
            actual_start_time=start_time,
            actual_end_time=end_time,
        )
        db.add(session)
        db.flush()
        db.add(JournalSessionSlot(session_id=session.id, slot_id=slot.id))
        created.append(session)
        add_audit_log(
            db, current_user.id, "SESSION_CREATED_BY_CLASS", "DailyJournal",
            journal.id,
            f"Akun kelas mengisi JP {slot.jp_number}; guru terjadwal: {teacher.full_name}.",
        )

    db.commit()
    return [build_journal_session_response(db, session) for session in created]


@app.get(
    "/journals/{journal_id}/sessions",
    response_model=list[JournalSessionResponse],
    tags=["Journal Sessions"],
    dependencies=[Depends(get_current_user)])
def get_journal_sessions(
    journal_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    journal = db.query(DailyJournal).filter(DailyJournal.id == journal_id).first()
    if journal is None:
        raise HTTPException(status_code=404, detail="Jurnal tidak ditemukan.")
    ensure_journal_access(db, journal, current_user)
    sessions = db.query(JournalSession).filter(
        JournalSession.journal_id == journal_id
    ).order_by(JournalSession.actual_start_time).all()
    return [build_journal_session_response(db, session) for session in sessions]


def build_attendance_response(db: Session, record: AttendanceRecord):
    student = db.query(Student).filter(Student.id == record.student_id).first()
    teacher = db.query(User).filter(User.id == record.teacher_id).first()
    slot = db.query(ScheduleSlot).filter(ScheduleSlot.id == record.slot_id).first()
    return AttendanceResponse(
        id=record.id, session_id=record.session_id, slot_id=slot.id,
        jp_number=slot.jp_number, student_id=student.id,
        student_name=student.full_name, teacher_id=teacher.id,
        teacher_name=teacher.full_name,
        attendance_status=record.attendance_status, recorded_at=record.recorded_at,
    )


@app.post(
    "/journal-sessions/{session_id}/attendance",
    response_model=AttendanceResponse,
    status_code=status.HTTP_201_CREATED,
    tags=["Attendance"],
    dependencies=[Depends(get_current_user)])
def create_attendance(
    session_id: int,
    data: AttendanceCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    if current_user.id != data.teacher_id:
        raise HTTPException(status_code=403, detail="Token login harus milik guru pengajar sesi ini.")
    session = db.query(JournalSession).filter(JournalSession.id == session_id).first()
    if session is None:
        raise HTTPException(status_code=404, detail="Sesi pembelajaran tidak ditemukan.")

    journal = db.query(DailyJournal).filter(DailyJournal.id == session.journal_id).first()
    if journal.status != "DRAFT":
        raise HTTPException(status_code=400, detail="Absensi hanya dapat diisi saat jurnal berstatus DRAFT.")

    if data.teacher_id != session.teacher_id:
        raise HTTPException(status_code=403, detail="Hanya guru pengajar sesi ini yang boleh mengisi absensi.")
    teacher = db.query(User).filter(User.id == data.teacher_id).first()
    if teacher is None or teacher.role != "teacher" or not teacher.is_active:
        raise HTTPException(status_code=403, detail="Akun pengisi harus guru yang aktif.")

    session_slot = db.query(JournalSessionSlot).filter(
        JournalSessionSlot.session_id == session_id,
        JournalSessionSlot.slot_id == data.slot_id,
    ).first()
    if session_slot is None:
        raise HTTPException(status_code=400, detail="JP tersebut tidak termasuk dalam sesi ini.")

    student = db.query(Student).filter(Student.id == data.student_id).first()
    if student is None or not student.is_active:
        raise HTTPException(status_code=404, detail="Siswa tidak ditemukan atau tidak aktif.")
    if student.class_id != journal.class_id:
        raise HTTPException(status_code=400, detail="Siswa bukan anggota kelas pada jurnal ini.")

    existing = db.query(AttendanceRecord).filter(
        AttendanceRecord.session_id == session_id,
        AttendanceRecord.slot_id == data.slot_id,
        AttendanceRecord.student_id == data.student_id,
    ).first()
    if existing is not None:
        raise HTTPException(status_code=409, detail="Absensi siswa untuk JP ini sudah diisi.")

    record = AttendanceRecord(
        session_id=session_id, slot_id=data.slot_id,
        student_id=data.student_id, teacher_id=data.teacher_id,
        attendance_status=data.attendance_status,
    )
    db.add(record)
    db.flush()
    add_audit_log(db, current_user.id, "ATTENDANCE_RECORDED", "DailyJournal", journal.id, f"Absensi siswa {student.full_name} dicatat.")
    db.commit()
    db.refresh(record)
    return build_attendance_response(db, record)


@app.get(
    "/journal-sessions/{session_id}/attendance",
    response_model=list[AttendanceResponse],
    tags=["Attendance"],
    dependencies=[Depends(get_current_user)])
def get_session_attendance(
    session_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    session = db.query(JournalSession).filter(JournalSession.id == session_id).first()
    if session is None:
        raise HTTPException(status_code=404, detail="Sesi pembelajaran tidak ditemukan.")
    ensure_session_access(db, session, current_user)
    records = db.query(AttendanceRecord).filter(
        AttendanceRecord.session_id == session_id
    ).order_by(AttendanceRecord.slot_id, AttendanceRecord.student_id).all()
    return [build_attendance_response(db, record) for record in records]


@app.post(
    "/journal-sessions/{session_id}/attendance/batch",
    response_model=list[AttendanceResponse],
    status_code=status.HTTP_201_CREATED,
    tags=["Attendance"],
    dependencies=[Depends(get_current_user)])
def create_attendance_batch(
    session_id: int,
    data: AttendanceBatchCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    if current_user.id != data.teacher_id:
        raise HTTPException(status_code=403, detail="Token login harus milik guru pengajar sesi ini.")
    session = db.query(JournalSession).filter(JournalSession.id == session_id).first()
    if session is None:
        raise HTTPException(status_code=404, detail="Sesi pembelajaran tidak ditemukan.")
    journal = db.query(DailyJournal).filter(DailyJournal.id == session.journal_id).first()
    if journal.status != "DRAFT":
        raise HTTPException(status_code=400, detail="Absensi hanya dapat diisi saat jurnal berstatus DRAFT.")
    if data.teacher_id != session.teacher_id:
        raise HTTPException(status_code=403, detail="Hanya guru pengajar sesi ini yang boleh mengisi absensi.")
    teacher = db.query(User).filter(User.id == data.teacher_id).first()
    if teacher is None or teacher.role != "teacher" or not teacher.is_active:
        raise HTTPException(status_code=403, detail="Akun pengisi harus guru yang aktif.")

    session_slot = db.query(JournalSessionSlot).filter(
        JournalSessionSlot.session_id == session_id,
        JournalSessionSlot.slot_id == data.slot_id,
    ).first()
    if session_slot is None:
        raise HTTPException(status_code=400, detail="JP tersebut tidak termasuk dalam sesi ini.")

    student_ids = [item.student_id for item in data.records]
    students = db.query(Student).filter(Student.id.in_(student_ids)).all()
    student_map = {student.id: student for student in students}
    if len(student_map) != len(student_ids):
        raise HTTPException(status_code=404, detail="Satu atau beberapa siswa tidak ditemukan.")
    for student in students:
        if not student.is_active:
            raise HTTPException(status_code=400, detail=f"Siswa {student.full_name} tidak aktif.")
        if student.class_id != journal.class_id:
            raise HTTPException(status_code=400, detail=f"Siswa {student.full_name} bukan anggota kelas jurnal.")

    existing_ids = {row.student_id for row in db.query(AttendanceRecord).filter(
        AttendanceRecord.session_id == session_id,
        AttendanceRecord.slot_id == data.slot_id,
        AttendanceRecord.student_id.in_(student_ids),
    ).all()}
    if existing_ids:
        raise HTTPException(status_code=409, detail="Sebagian siswa sudah memiliki catatan absensi untuk JP ini.")

    records = [AttendanceRecord(
        session_id=session_id, slot_id=data.slot_id,
        student_id=item.student_id, teacher_id=data.teacher_id,
        attendance_status=item.attendance_status,
    ) for item in data.records]
    db.add_all(records)
    add_audit_log(db, current_user.id, "ATTENDANCE_BATCH_RECORDED", "DailyJournal", journal.id, f"Absensi {len(records)} siswa dicatat sekaligus.")
    db.commit()
    for record in records:
        db.refresh(record)
    return [build_attendance_response(db, record) for record in records]


def build_class_attendance_response(
    db: Session, record: ClassAttendanceRecord
):
    teacher = db.query(User).filter(User.id == record.teacher_id).first()
    slot = db.query(ScheduleSlot).filter(ScheduleSlot.id == record.slot_id).first()
    return ClassAttendanceRecordResponse(
        id=record.id,
        session_id=record.session_id,
        slot_id=record.slot_id,
        class_id=record.class_id,
        attendance_number=record.attendance_number,
        jp_number=slot.jp_number,
        teacher_id=teacher.id,
        teacher_name=teacher.full_name,
        attendance_status=record.attendance_status,
        recorded_at=record.recorded_at,
    )


@app.get(
    "/journal-sessions/{session_id}/class-attendance",
    response_model=list[ClassAttendanceRecordResponse],
    tags=["Attendance"],
    dependencies=[Depends(get_current_user)],
)
def get_class_attendance(
    session_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    session = db.query(JournalSession).filter(JournalSession.id == session_id).first()
    if session is None:
        raise HTTPException(status_code=404, detail="Sesi pembelajaran tidak ditemukan.")
    ensure_session_access(db, session, current_user)
    records = db.query(ClassAttendanceRecord).filter(
        ClassAttendanceRecord.session_id == session_id
    ).order_by(
        ClassAttendanceRecord.slot_id,
        ClassAttendanceRecord.attendance_number,
    ).all()
    return [build_class_attendance_response(db, row) for row in records]


@app.post(
    "/journal-sessions/{session_id}/class-attendance",
    response_model=list[ClassAttendanceRecordResponse],
    status_code=status.HTTP_201_CREATED,
    tags=["Attendance"],
    dependencies=[Depends(get_current_user)],
)
def create_class_attendance_batch(
    session_id: int,
    data: ClassAttendanceBatchCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    session = db.query(JournalSession).filter(JournalSession.id == session_id).first()
    if session is None:
        raise HTTPException(status_code=404, detail="Sesi pembelajaran tidak ditemukan.")
    journal = db.query(DailyJournal).filter(DailyJournal.id == session.journal_id).first()
    if journal.status != "DRAFT":
        raise HTTPException(status_code=409, detail="Absensi hanya dapat diisi saat jurnal berstatus DRAFT.")
    if not data.confirmed:
        raise HTTPException(
            status_code=400,
            detail="Konfirmasi wajib: pastikan seluruh nomor absen sudah diperiksa; nomor yang tidak dicantumkan akan dianggap hadir.",
        )
    if data.teacher_id != session.teacher_id:
        raise HTTPException(status_code=400, detail="Identitas guru harus sesuai guru terjadwal pada sesi ini.")

    teacher = db.query(User).filter(
        User.id == session.teacher_id,
        User.role == "teacher",
        User.is_active.is_(True),
    ).first()
    if teacher is None:
        raise HTTPException(status_code=403, detail="Guru terjadwal tidak aktif atau tidak valid.")

    if current_user.role == "teacher":
        if current_user.id != session.teacher_id:
            raise HTTPException(status_code=403, detail="Hanya guru pengajar sesi ini yang boleh mengisi absensi.")
    elif current_user.role == "class_officer":
        if journal.officer_user_id != current_user.id:
            raise HTTPException(status_code=403, detail="Akun kelas ini bukan pemilik jurnal.")
        officer_period = db.query(ClassOfficerPeriod.id).filter(
            ClassOfficerPeriod.class_id == journal.class_id,
            ClassOfficerPeriod.user_id == current_user.id,
            ClassOfficerPeriod.start_date <= journal.journal_date,
            (ClassOfficerPeriod.end_date.is_(None))
            | (ClassOfficerPeriod.end_date >= journal.journal_date),
        ).first()
        if officer_period is None:
            raise HTTPException(status_code=403, detail="Akun ini bukan petugas kelas pada tanggal jurnal.")
    else:
        raise HTTPException(status_code=403, detail="Hanya guru pengajar atau akun kelas yang dapat mengisi absensi.")

    session_slot = db.query(JournalSessionSlot).filter(
        JournalSessionSlot.session_id == session_id,
        JournalSessionSlot.slot_id == data.slot_id,
    ).first()
    if session_slot is None:
        raise HTTPException(status_code=400, detail="JP tersebut tidak termasuk dalam sesi ini.")

    active_numbers = {
        row.attendance_number for row in db.query(ClassRosterNumber).filter(
            ClassRosterNumber.class_id == journal.class_id,
            ClassRosterNumber.is_active.is_(True),
        ).all()
    }
    if not active_numbers:
        raise HTTPException(status_code=400, detail="Daftar nomor absen kelas belum dikonfigurasi.")

    exceptions = {
        item.attendance_number: item.attendance_status for item in data.records
    }
    invalid_numbers = set(exceptions) - active_numbers
    if invalid_numbers:
        raise HTTPException(
            status_code=400,
            detail=f"Nomor absen tidak terdaftar di kelas: {', '.join(map(str, sorted(invalid_numbers)))}.",
        )

    existing_records = db.query(ClassAttendanceRecord).filter(
        ClassAttendanceRecord.session_id == session_id,
        ClassAttendanceRecord.slot_id == data.slot_id,
    ).first()
    legacy_records = db.query(AttendanceRecord).filter(
        AttendanceRecord.session_id == session_id,
        AttendanceRecord.slot_id == data.slot_id,
    ).first()
    if existing_records is not None or legacy_records is not None:
        raise HTTPException(
            status_code=409,
            detail="Absensi JP ini sudah dikonfirmasi dan terkunci oleh pengisi pertama.",
        )

    # Semua nomor disimpan: pengecualian memakai status yang dipilih, sisanya HADIR.
    records = [
        ClassAttendanceRecord(
            session_id=session_id,
            slot_id=data.slot_id,
            class_id=journal.class_id,
            attendance_number=number,
            teacher_id=session.teacher_id,
            attendance_status=exceptions.get(number, "PRESENT"),
        )
        for number in sorted(active_numbers)
    ]
    db.add_all(records)
    add_audit_log(
        db, current_user.id, "CLASS_ATTENDANCE_CONFIRMED", "DailyJournal",
        journal.id,
        f"Absensi JP {db.query(ScheduleSlot).filter(ScheduleSlot.id == data.slot_id).first().jp_number} dikonfirmasi; {len(exceptions)} pengecualian, {len(records) - len(exceptions)} hadir.",
    )
    db.commit()
    for row in records:
        db.refresh(row)
    return [build_class_attendance_response(db, row) for row in records]


@app.post(
    "/journal-sessions/{session_id}/class-attendance/combined",
    response_model=list[ClassAttendanceRecordResponse],
    status_code=status.HTTP_201_CREATED,
    tags=["Attendance"],
    dependencies=[Depends(require_roles("teacher"))],
)
def create_combined_session_attendance(
    session_id: int,
    data: ClassAttendanceSessionBatchCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Konfirmasi absensi satu kali untuk seluruh JP dalam sesi gabungan."""
    session = db.query(JournalSession).filter(JournalSession.id == session_id).first()
    if session is None:
        raise HTTPException(status_code=404, detail="Sesi pembelajaran tidak ditemukan.")
    if session.teacher_id != current_user.id:
        raise HTTPException(status_code=403, detail="Hanya guru pengajar sesi ini yang boleh mengisi absensi.")

    journal = db.query(DailyJournal).filter(DailyJournal.id == session.journal_id).first()
    if journal is None:
        raise HTTPException(status_code=404, detail="Jurnal tidak ditemukan.")
    if journal.status != "DRAFT":
        raise HTTPException(status_code=409, detail="Absensi hanya dapat diisi saat jurnal berstatus DRAFT.")
    if not data.confirmed:
        raise HTTPException(status_code=400, detail="Konfirmasi wajib sebelum menyimpan absensi.")

    slots = db.query(JournalSessionSlot).filter(
        JournalSessionSlot.session_id == session_id
    ).all()
    if not slots:
        raise HTTPException(status_code=409, detail="Sesi ini belum memiliki JP yang terhubung.")

    active_numbers = {
        row.attendance_number for row in db.query(ClassRosterNumber).filter(
            ClassRosterNumber.class_id == journal.class_id,
            ClassRosterNumber.is_active.is_(True),
        ).all()
    }
    if not active_numbers:
        raise HTTPException(status_code=400, detail="Daftar nomor absen kelas belum dikonfigurasi.")

    exceptions = {item.attendance_number: item.attendance_status for item in data.records}
    invalid_numbers = set(exceptions) - active_numbers
    if invalid_numbers:
        raise HTTPException(
            status_code=400,
            detail=f"Nomor absen tidak terdaftar di kelas: {', '.join(map(str, sorted(invalid_numbers)))}.",
        )

    slot_ids = [link.slot_id for link in slots]
    existing = db.query(ClassAttendanceRecord).filter(
        ClassAttendanceRecord.session_id == session_id,
        ClassAttendanceRecord.slot_id.in_(slot_ids),
    ).first()
    legacy = db.query(AttendanceRecord).filter(
        AttendanceRecord.session_id == session_id,
        AttendanceRecord.slot_id.in_(slot_ids),
    ).first()
    if existing is not None or legacy is not None:
        raise HTTPException(status_code=409, detail="Absensi sesi ini sudah pernah dikonfirmasi dan terkunci.")

    records = [
        ClassAttendanceRecord(
            session_id=session_id,
            slot_id=slot_id,
            class_id=journal.class_id,
            attendance_number=number,
            teacher_id=current_user.id,
            attendance_status=exceptions.get(number, "PRESENT"),
        )
        for slot_id in slot_ids
        for number in sorted(active_numbers)
    ]
    try:
        db.add_all(records)
        add_audit_log(
            db, current_user.id, "COMBINED_CLASS_ATTENDANCE_CONFIRMED",
            "JournalSession", session_id,
            f"Absensi sesi gabungan JP {', '.join(str(db.query(ScheduleSlot).filter(ScheduleSlot.id == slot_id).first().jp_number) for slot_id in slot_ids)} dikonfirmasi; {len(active_numbers)} siswa per JP.",
        )
        db.commit()
    except Exception:
        db.rollback()
        raise
    for record in records:
        db.refresh(record)
    return [build_class_attendance_response(db, record) for record in records]


@app.put(
    "/class-attendance/{record_id}",
    response_model=ClassAttendanceRecordResponse,
    tags=["Attendance"],
    dependencies=[Depends(require_roles("admin"))],
)
def correct_class_attendance_record(
    record_id: int,
    data: ClassAttendanceRecordUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    record = db.query(ClassAttendanceRecord).filter(
        ClassAttendanceRecord.id == record_id
    ).first()
    if record is None:
        raise HTTPException(status_code=404, detail="Catatan absensi tidak ditemukan.")
    session = db.query(JournalSession).filter(
        JournalSession.id == record.session_id
    ).first()
    journal = db.query(DailyJournal).filter(
        DailyJournal.id == session.journal_id
    ).first()
    if journal.status != "DRAFT":
        raise HTTPException(
            status_code=409,
            detail="Koreksi admin hanya dapat dilakukan pada jurnal yang masih Draft atau sudah dibuka untuk perbaikan.",
        )
    old_status = record.attendance_status
    record.attendance_status = data.attendance_status
    add_audit_log(
        db, current_user.id, "CLASS_ATTENDANCE_ADMIN_CORRECTED",
        "DailyJournal", journal.id,
        f"Admin mengoreksi nomor {record.attendance_number} JP {record.slot_id}: {old_status} menjadi {data.attendance_status}.",
    )
    db.commit()
    db.refresh(record)
    return build_class_attendance_response(db, record)


@app.get(
    "/journal-sessions/{session_id}/attendance/completeness",
    response_model=list[AttendanceCompletenessResponse],
    tags=["Attendance"],
    dependencies=[Depends(get_current_user)])
def get_attendance_completeness(
    session_id: int,
    slot_id: int | None = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    session = db.query(JournalSession).filter(JournalSession.id == session_id).first()
    if session is None:
        raise HTTPException(status_code=404, detail="Sesi pembelajaran tidak ditemukan.")
    journal = ensure_session_access(db, session, current_user)
    links = db.query(JournalSessionSlot).filter(
        JournalSessionSlot.session_id == session_id
    ).all()
    slot_ids = [link.slot_id for link in links]
    if slot_id is not None and slot_id not in slot_ids:
        raise HTTPException(status_code=400, detail="JP tersebut tidak termasuk dalam sesi ini.")
    if slot_id is not None:
        slot_ids = [slot_id]

    roster_numbers = [
        row.attendance_number for row in db.query(ClassRosterNumber).filter(
            ClassRosterNumber.class_id == journal.class_id,
            ClassRosterNumber.is_active.is_(True),
        ).order_by(ClassRosterNumber.attendance_number).all()
    ]
    legacy_students = []
    if not roster_numbers:
        legacy_students = db.query(Student).filter(
            Student.class_id == journal.class_id, Student.is_active.is_(True)
        ).order_by(Student.id).all()
    results = []
    for current_slot_id in slot_ids:
        slot = db.query(ScheduleSlot).filter(ScheduleSlot.id == current_slot_id).first()
        if roster_numbers:
            attendance = db.query(ClassAttendanceRecord).filter(
                ClassAttendanceRecord.session_id == session_id,
                ClassAttendanceRecord.slot_id == current_slot_id,
            ).all()
            recorded_numbers = {record.attendance_number for record in attendance}
            missing = [
                {"attendance_number": number}
                for number in roster_numbers if number not in recorded_numbers
            ]
            recorded_count = len(recorded_numbers)
            total_count = len(roster_numbers)
        else:
            attendance = db.query(AttendanceRecord).filter(
                AttendanceRecord.session_id == session_id,
                AttendanceRecord.slot_id == current_slot_id,
            ).all()
            recorded_ids = {record.student_id for record in attendance}
            missing = [
                {"student_id": student.id, "nis": student.nis, "full_name": student.full_name}
                for student in legacy_students if student.id not in recorded_ids
            ]
            recorded_count = len(recorded_ids)
            total_count = len(legacy_students)
        results.append(AttendanceCompletenessResponse(
            session_id=session_id, slot_id=current_slot_id, jp_number=slot.jp_number,
            total_students=total_count, recorded_count=recorded_count,
            missing_count=len(missing), missing_students=missing,
        ))
    return results


@app.post("/journals/{journal_id}/revision/start", response_model=DailyJournalResponse, tags=["Daily Journals"], dependencies=[Depends(get_current_user)])
def start_journal_revision(
    journal_id: int, data: JournalRevisionStart,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    if current_user.id != data.officer_user_id:
        raise HTTPException(status_code=403, detail="Token login harus milik petugas kelas.")
    journal = db.query(DailyJournal).filter(DailyJournal.id == journal_id).first()
    if journal is None:
        raise HTTPException(status_code=404, detail="Jurnal tidak ditemukan.")
    if journal.status != "REVISION_REQUIRED":
        raise HTTPException(status_code=400, detail="Jurnal tidak sedang menunggu revisi.")
    if data.officer_user_id != journal.officer_user_id:
        raise HTTPException(status_code=403, detail="Hanya petugas jurnal yang ditetapkan yang dapat memperbaiki.")
    journal.status = "DRAFT"
    add_audit_log(db, current_user.id, "JOURNAL_REVISION_STARTED", "DailyJournal", journal.id, "Petugas mulai memperbaiki jurnal.")
    db.commit()
    db.refresh(journal)
    return journal


@app.put("/journal-sessions/{session_id}", response_model=JournalSessionResponse, tags=["Journal Sessions"], dependencies=[Depends(get_current_user)])
def update_journal_session(
    session_id: int, data: JournalSessionUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    session = db.query(JournalSession).filter(JournalSession.id == session_id).first()
    if session is None:
        raise HTTPException(status_code=404, detail="Sesi tidak ditemukan.")
    if current_user.role != "admin":
        raise HTTPException(
            status_code=403,
            detail="JP yang sudah diisi terkunci; hanya admin yang dapat melakukan koreksi.",
        )
    journal = db.query(DailyJournal).filter(DailyJournal.id == session.journal_id).first()
    if journal.status != "DRAFT":
        raise HTTPException(status_code=409, detail="Koreksi hanya dapat dilakukan saat jurnal masih Draft.")
    previous = {
        "material": session.material,
        "actual_start_time": session.actual_start_time,
        "actual_end_time": session.actual_end_time,
    }
    session.material = data.material.strip()
    session.actual_start_time = data.actual_start_time
    session.actual_end_time = data.actual_end_time
    add_audit_log(
        db, current_user.id, "SESSION_ADMIN_CORRECTED", "DailyJournal",
        journal.id,
        f"Admin mengoreksi sesi {session.id}; sebelum={json.dumps(previous, ensure_ascii=False)}; sesudah={json.dumps(data.model_dump(), ensure_ascii=False)}.",
    )
    db.commit()
    db.refresh(session)
    return build_journal_session_response(db, session)


@app.put("/attendance/{attendance_id}", response_model=AttendanceResponse, tags=["Attendance"], dependencies=[Depends(get_current_user)])
def update_attendance(
    attendance_id: int, data: AttendanceUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    if current_user.id != data.teacher_id:
        raise HTTPException(status_code=403, detail="Token login harus milik guru pengajar sesi ini.")
    record = db.query(AttendanceRecord).filter(AttendanceRecord.id == attendance_id).first()
    if record is None:
        raise HTTPException(status_code=404, detail="Catatan absensi tidak ditemukan.")
    session = db.query(JournalSession).filter(JournalSession.id == record.session_id).first()
    journal = db.query(DailyJournal).filter(DailyJournal.id == session.journal_id).first()
    if journal.status != "DRAFT":
        raise HTTPException(status_code=400, detail="Absensi hanya dapat diperbaiki saat jurnal DRAFT.")
    if data.teacher_id != session.teacher_id:
        raise HTTPException(status_code=403, detail="Hanya guru pengajar sesi ini yang dapat memperbaiki absensi.")
    teacher = db.query(User).filter(User.id == data.teacher_id).first()
    if teacher is None or teacher.role != "teacher" or not teacher.is_active:
        raise HTTPException(status_code=403, detail="Akun pengisi harus guru yang aktif.")
    record.teacher_id = data.teacher_id
    record.attendance_status = data.attendance_status
    add_audit_log(db, current_user.id, "ATTENDANCE_UPDATED", "DailyJournal", journal.id, f"Status absensi siswa {record.student_id} diperbarui.")
    db.commit()
    db.refresh(record)
    return build_attendance_response(db, record)


@app.post(
    "/journals/{journal_id}/submit",
    response_model=DailyJournalResponse,
    tags=["Daily Journals"],
    dependencies=[Depends(get_current_user)])
def submit_daily_journal(
    journal_id: int,
    data: JournalSubmitRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    if current_user.id != data.officer_user_id:
        raise HTTPException(status_code=403, detail="Token login harus milik petugas kelas yang mengirim jurnal.")
    journal = db.query(DailyJournal).filter(DailyJournal.id == journal_id).first()
    if journal is None:
        raise HTTPException(status_code=404, detail="Jurnal tidak ditemukan.")
    if journal.status != "DRAFT":
        raise HTTPException(status_code=400, detail="Hanya jurnal DRAFT yang dapat dikirim.")
    if data.officer_user_id != journal.officer_user_id:
        raise HTTPException(status_code=403, detail="Hanya petugas jurnal yang ditetapkan yang dapat mengirim.")

    officer_period = db.query(ClassOfficerPeriod).filter(
        ClassOfficerPeriod.class_id == journal.class_id,
        ClassOfficerPeriod.user_id == data.officer_user_id,
        ClassOfficerPeriod.start_date <= journal.journal_date,
    ).filter(
        (ClassOfficerPeriod.end_date.is_(None))
        | (ClassOfficerPeriod.end_date >= journal.journal_date)
    ).first()
    if officer_period is None:
        raise HTTPException(status_code=403, detail="Petugas tidak terdaftar pada tanggal jurnal.")

    expected_slots = db.query(ScheduleSlot).filter(
        ScheduleSlot.class_id == journal.class_id,
        ScheduleSlot.day_of_week == journal.journal_date.strftime("%A"),
        ScheduleSlot.slot_type == "LESSON",
        ScheduleSlot.jp_number.is_not(None),
        ScheduleSlot.is_active.is_(True),
    ).all()
    sessions = db.query(JournalSession).filter(JournalSession.journal_id == journal_id).all()
    session_slot_ids = set()
    for session in sessions:
        links = db.query(JournalSessionSlot).filter(
            JournalSessionSlot.session_id == session.id
        ).all()
        session_slot_ids.update(link.slot_id for link in links)

    expected_slot_ids = {slot.id for slot in expected_slots}
    missing_sessions = expected_slot_ids - session_slot_ids
    if missing_sessions:
        raise HTTPException(
            status_code=400,
            detail=f"Masih ada {len(missing_sessions)} JP pelajaran yang belum dicatat dalam sesi.",
        )

    active_roster_numbers = {
        row.attendance_number for row in db.query(ClassRosterNumber).filter(
            ClassRosterNumber.class_id == journal.class_id,
            ClassRosterNumber.is_active.is_(True),
        ).all()
    }
    active_students = []
    if not active_roster_numbers:
        active_students = db.query(Student).filter(
            Student.class_id == journal.class_id,
            Student.is_active.is_(True),
        ).all()
    for session in sessions:
        links = db.query(JournalSessionSlot).filter(
            JournalSessionSlot.session_id == session.id
        ).all()
        for link in links:
            if not (session.material or "").strip():
                slot = db.query(ScheduleSlot).filter(
                    ScheduleSlot.id == link.slot_id
                ).first()
                raise HTTPException(
                    status_code=400,
                    detail=f"Materi JP {slot.jp_number} belum diisi.",
                )
            if active_roster_numbers:
                attendance_numbers = {
                    row.attendance_number for row in db.query(ClassAttendanceRecord).filter(
                        ClassAttendanceRecord.session_id == session.id,
                        ClassAttendanceRecord.slot_id == link.slot_id,
                    ).all()
                }
                missing_count = len(active_roster_numbers - attendance_numbers)
            else:
                attendance_ids = {
                    row.student_id for row in db.query(AttendanceRecord).filter(
                        AttendanceRecord.session_id == session.id,
                        AttendanceRecord.slot_id == link.slot_id,
                    ).all()
                }
                missing_count = sum(
                    1 for student in active_students if student.id not in attendance_ids
                )
            if missing_count:
                slot = db.query(ScheduleSlot).filter(
                    ScheduleSlot.id == link.slot_id
                ).first()
                raise HTTPException(
                    status_code=400,
                    detail=f"Absensi JP {slot.jp_number} belum lengkap: {missing_count} nomor absen belum dicatat.",
                )

    previous_revision = db.query(JournalReview).filter(
        JournalReview.journal_id == journal_id,
        JournalReview.decision == "REQUEST_REVISION",
    ).first()
    is_resubmission = previous_revision is not None
    submitted_now = datetime.now(SCHOOL_TIMEZONE)
    journal.submitted_at = submitted_now.replace(tzinfo=None)
    journal.is_late = (
        submitted_now.date() > journal.journal_date
        or (
            submitted_now.date() == journal.journal_date
            and submitted_now.time().replace(tzinfo=None) > DAILY_REPORT_CUTOFF
        )
    )
    journal.status = "RESUBMITTED" if is_resubmission else "SUBMITTED"

    classroom = db.query(Classroom).filter(Classroom.id == journal.class_id).first()
    duty_teachers = db.query(DutyRoster).filter(
        DutyRoster.duty_date == journal.journal_date
    ).all()
    notification_type = "JOURNAL_RESUBMITTED" if is_resubmission else "JOURNAL_SUBMITTED"
    notification_title = "Jurnal dikirim ulang" if is_resubmission else "Jurnal baru menunggu pemeriksaan"
    notification_message = (
        f"Jurnal kelas {classroom.name} tanggal {journal.journal_date} "
        f"{'dikirim ulang' if is_resubmission else 'telah dikirim'} dan menunggu pemeriksaan."
    )
    for duty_teacher in duty_teachers:
        add_notification(
            db, duty_teacher.teacher_user_id, journal.id, notification_type,
            notification_title, notification_message,
        )
    add_audit_log(
        db, current_user.id, notification_type, "DailyJournal", journal.id,
        f"Jurnal kelas {classroom.name} dikirim dengan status {journal.status}.",
    )

    db.commit()
    db.refresh(journal)
    return journal


@app.post("/duty-rosters", response_model=DutyRosterResponse, status_code=status.HTTP_201_CREATED, tags=["Duty Rosters"], dependencies=[Depends(require_roles("admin"))])
def create_duty_roster(
    data: DutyRosterCreate, db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    if current_user.id != data.assigned_by_user_id:
        raise HTTPException(status_code=403, detail="Token login harus milik admin yang membuat penugasan.")
    admin = db.query(User).filter(User.id == data.assigned_by_user_id).first()
    if admin is None or admin.role != "admin" or not admin.is_active:
        raise HTTPException(status_code=403, detail="Penugasan hanya dapat dibuat oleh akun admin aktif.")
    teacher = db.query(User).filter(User.id == data.teacher_user_id).first()
    if teacher is None or teacher.role != "teacher" or not teacher.is_active:
        raise HTTPException(status_code=400, detail="Guru piket harus menggunakan akun guru aktif.")
    duty_count = db.query(DutyRoster).filter(
        DutyRoster.duty_date == data.duty_date,
    ).count()
    if duty_count >= 2:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Maksimal dua guru piket dapat ditugaskan pada satu tanggal.",
        )
    existing = db.query(DutyRoster).filter(
        DutyRoster.duty_date == data.duty_date,
        DutyRoster.teacher_user_id == data.teacher_user_id,
    ).first()
    if existing is not None:
        raise HTTPException(status_code=409, detail="Guru tersebut sudah ditugaskan pada tanggal itu.")
    roster = DutyRoster(
        duty_date=data.duty_date,
        teacher_user_id=data.teacher_user_id,
        assigned_by_user_id=data.assigned_by_user_id,
    )
    db.add(roster)
    db.flush()
    add_audit_log(db, current_user.id, "DUTY_ROSTER_CREATED", "DutyRoster", roster.id, f"Guru {teacher.full_name} ditugaskan sebagai piket pada {data.duty_date}.")
    db.commit()
    db.refresh(roster)
    return DutyRosterResponse(
        id=roster.id, duty_date=roster.duty_date,
        teacher_user_id=teacher.id, teacher_name=teacher.full_name,
        username=teacher.username, assigned_by_user_id=roster.assigned_by_user_id,
    )


@app.get("/duty-rosters", response_model=list[DutyRosterResponse], tags=["Duty Rosters"], dependencies=[Depends(get_current_user)])
def get_duty_rosters(
    duty_date: date | None = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    query = db.query(DutyRoster)
    if current_user.role == "teacher":
        query = query.filter(DutyRoster.teacher_user_id == current_user.id)
    elif current_user.role != "admin":
        raise HTTPException(status_code=403, detail="Hanya admin dan guru yang dapat melihat jadwal piket.")
    if duty_date is not None:
        query = query.filter(DutyRoster.duty_date == duty_date)
    rosters = query.order_by(DutyRoster.duty_date, DutyRoster.id).all()
    results = []
    for roster in rosters:
        teacher = db.query(User).filter(User.id == roster.teacher_user_id).first()
        results.append(DutyRosterResponse(
            id=roster.id, duty_date=roster.duty_date,
            teacher_user_id=roster.teacher_user_id, teacher_name=teacher.full_name,
            username=teacher.username, assigned_by_user_id=roster.assigned_by_user_id,
        ))
    return results


@app.delete("/duty-rosters/{roster_id}", status_code=status.HTTP_204_NO_CONTENT, tags=["Duty Rosters"], dependencies=[Depends(require_roles("admin"))])
def delete_duty_roster(
    roster_id: int, admin_user_id: int, db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    if current_user.id != admin_user_id:
        raise HTTPException(status_code=403, detail="Token login harus milik admin.")
    admin = db.query(User).filter(User.id == admin_user_id).first()
    if admin is None or admin.role != "admin" or not admin.is_active:
        raise HTTPException(status_code=403, detail="Hanya admin aktif yang dapat menghapus penugasan.")
    roster = db.query(DutyRoster).filter(DutyRoster.id == roster_id).first()
    if roster is None:
        raise HTTPException(status_code=404, detail="Penugasan piket tidak ditemukan.")
    db.delete(roster)
    add_audit_log(db, current_user.id, "DUTY_ROSTER_DELETED", "DutyRoster", roster_id, "Penugasan guru piket dihapus.")
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@app.get("/reviews/inbox", response_model=list[DailyJournalResponse], tags=["Journal Reviews"], dependencies=[Depends(require_roles("teacher"))])
def get_review_inbox(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    if current_user.role != "teacher" or not current_user.is_active:
        raise HTTPException(status_code=403, detail="Antrean pemeriksaan hanya untuk akun guru aktif.")

    assigned_dates = db.query(DutyRoster.duty_date).filter(
        DutyRoster.teacher_user_id == current_user.id
    )
    return db.query(DailyJournal).filter(
        DailyJournal.status.in_(["SUBMITTED", "RESUBMITTED"]),
        DailyJournal.journal_date.in_(assigned_dates),
    ).order_by(DailyJournal.journal_date, DailyJournal.id).all()


@app.post("/journals/{journal_id}/review", response_model=JournalReviewResponse, status_code=status.HTTP_201_CREATED, tags=["Journal Reviews"], dependencies=[Depends(get_current_user)])
def review_daily_journal(
    journal_id: int, data: JournalReviewCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    if current_user.id != data.reviewer_user_id:
        raise HTTPException(status_code=403, detail="Token login harus milik guru piket yang memeriksa.")
    journal = db.query(DailyJournal).filter(DailyJournal.id == journal_id).first()
    if journal is None:
        raise HTTPException(status_code=404, detail="Jurnal tidak ditemukan.")
    if journal.status not in ("SUBMITTED", "RESUBMITTED"):
        raise HTTPException(status_code=400, detail="Jurnal belum dikirim atau sudah diperiksa.")
    reviewer = db.query(User).filter(User.id == data.reviewer_user_id).first()
    if reviewer is None or reviewer.role != "teacher" or not reviewer.is_active:
        raise HTTPException(status_code=403, detail="Pemeriksa harus akun guru yang aktif.")
    duty = db.query(DutyRoster).filter(
        DutyRoster.duty_date == journal.journal_date,
        DutyRoster.teacher_user_id == reviewer.id,
    ).first()
    if duty is None:
        raise HTTPException(status_code=403, detail="Guru tidak terdaftar sebagai petugas piket pada tanggal jurnal.")
    status_by_decision = {
        "APPROVE": "APPROVED",
        "REQUEST_REVISION": "REVISION_REQUIRED",
    }
    journal.status = status_by_decision[data.decision]
    review = JournalReview(journal_id=journal_id, reviewer_user_id=reviewer.id, decision=data.decision, notes=data.notes.strip() if data.notes else None)
    db.add(review)

    notification_details = {
        "APPROVE": ("JOURNAL_APPROVED", "Jurnal disetujui", "Jurnal kelas ini telah disetujui oleh guru piket."),
        "REQUEST_REVISION": ("REVISION_REQUESTED", "Jurnal perlu diperbaiki", "Guru piket meminta perbaikan pada jurnal ini."),
    }
    notification_type, notification_title, notification_message = notification_details[data.decision]
    if data.notes:
        notification_message += f" Catatan: {data.notes.strip()}"
    add_notification(
        db, journal.officer_user_id, journal.id, notification_type,
        notification_title, notification_message,
    )
    add_audit_log(
        db, current_user.id, f"JOURNAL_{data.decision}", "DailyJournal", journal.id,
        f"Guru piket memberi keputusan {data.decision} pada jurnal."
        + (f" Catatan: {data.notes.strip()}" if data.notes else ""),
    )

    db.commit()
    db.refresh(review)
    return JournalReviewResponse(id=review.id, journal_id=review.journal_id, reviewer_user_id=review.reviewer_user_id, reviewer_name=reviewer.full_name, decision=review.decision, notes=review.notes, reviewed_at=review.reviewed_at)


@app.get("/journals/{journal_id}/reviews", response_model=list[JournalReviewResponse], tags=["Journal Reviews"], dependencies=[Depends(get_current_user)])
def get_journal_reviews(
    journal_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    journal = db.query(DailyJournal).filter(DailyJournal.id == journal_id).first()
    if journal is None:
        raise HTTPException(status_code=404, detail="Jurnal tidak ditemukan.")
    ensure_journal_access(db, journal, current_user)
    reviews = db.query(JournalReview).filter(JournalReview.journal_id == journal_id).order_by(JournalReview.reviewed_at, JournalReview.id).all()
    results = []
    for review in reviews:
        reviewer = db.query(User).filter(User.id == review.reviewer_user_id).first()
        results.append(JournalReviewResponse(id=review.id, journal_id=review.journal_id, reviewer_user_id=review.reviewer_user_id, reviewer_name=reviewer.full_name, decision=review.decision, notes=review.notes, reviewed_at=review.reviewed_at))
    return results


def build_attendance_report(
    db: Session, class_id: int, start_date: date, end_date: date
) -> AttendanceReportResponse:
    if end_date < start_date:
        raise HTTPException(status_code=422, detail="Tanggal akhir tidak boleh sebelum tanggal awal.")
    if (end_date - start_date).days > 366:
        raise HTTPException(status_code=422, detail="Rentang laporan maksimal 366 hari.")

    classroom = db.query(Classroom).filter(Classroom.id == class_id).first()
    if classroom is None:
        raise HTTPException(status_code=404, detail="Kelas tidak ditemukan.")

    rows = db.query(AttendanceRecord, Student).join(
        Student, Student.id == AttendanceRecord.student_id
    ).join(
        JournalSession, JournalSession.id == AttendanceRecord.session_id
    ).join(
        DailyJournal, DailyJournal.id == JournalSession.journal_id
    ).filter(
        DailyJournal.class_id == class_id,
        DailyJournal.journal_date >= start_date,
        DailyJournal.journal_date <= end_date,
    ).order_by(Student.full_name, DailyJournal.journal_date).all()

    status_counts = {"PRESENT": 0, "SICK": 0, "PERMITTED": 0, "ABSENT": 0}
    student_totals = {}
    for record, student in rows:
        if student.id not in student_totals:
            student_totals[student.id] = {
                "student_id": student.id,
                "nis": student.nis,
                "full_name": student.full_name,
                "present": 0,
                "sick": 0,
                "permitted": 0,
                "absent": 0,
                "total": 0,
            }
        summary = student_totals[student.id]
        field = record.attendance_status.lower()
        if field in summary:
            summary[field] += 1
        if record.attendance_status in status_counts:
            status_counts[record.attendance_status] += 1
        summary["total"] += 1

    return AttendanceReportResponse(
        class_id=classroom.id,
        class_name=classroom.name,
        start_date=start_date,
        end_date=end_date,
        total_records=len(rows),
        status_counts=status_counts,
        students=[
            StudentAttendanceSummary(**item)
            for item in sorted(student_totals.values(), key=lambda row: row["full_name"])
        ],
    )


def build_kbm_implementation_report(
    db: Session, start_date: date, end_date: date, class_id: int | None = None
) -> dict:
    """Ringkas JP terjadwal dan tercatat berdasarkan jurnal serta sesi KBM."""
    if end_date < start_date or (end_date - start_date).days > 366:
        raise HTTPException(
            status_code=422,
            detail="Rentang tanggal tidak valid (maksimal 366 hari).",
        )

    class_query = db.query(Classroom).order_by(Classroom.name)
    if class_id is not None:
        class_query = class_query.filter(Classroom.id == class_id)
    classrooms = class_query.all()
    if class_id is not None and not classrooms:
        raise HTTPException(status_code=404, detail="Kelas tidak ditemukan.")

    journals_query = db.query(DailyJournal).filter(
        DailyJournal.journal_date >= start_date,
        DailyJournal.journal_date <= end_date,
    )
    if class_id is not None:
        journals_query = journals_query.filter(DailyJournal.class_id == class_id)
    journals = journals_query.all()
    journal_ids = [item.id for item in journals]
    journal_by_id = {item.id: item for item in journals}

    sessions = db.query(JournalSession).filter(
        JournalSession.journal_id.in_(journal_ids)
    ).all() if journal_ids else []
    session_ids = [item.id for item in sessions]
    links = db.query(JournalSessionSlot).filter(
        JournalSessionSlot.session_id.in_(session_ids)
    ).all() if session_ids else []
    slot_by_id = {
        item.id: item for item in db.query(ScheduleSlot).filter(
            ScheduleSlot.id.in_([link.slot_id for link in links])
        ).all()
    } if links else {}

    attendance_rows = db.query(ClassAttendanceRecord).filter(
        ClassAttendanceRecord.session_id.in_(session_ids)
    ).all() if session_ids else []
    attendance_counts = {
        "PRESENT": 0, "SICK": 0, "PERMITTED": 0, "DISPENSED": 0, "ABSENT": 0
    }
    for record in attendance_rows:
        if record.attendance_status in attendance_counts:
            attendance_counts[record.attendance_status] += 1

    journal_by_class = {}
    for journal in journals:
        journal_by_class.setdefault(journal.class_id, []).append(journal)
    sessions_by_class = {}
    for session in sessions:
        journal = journal_by_id[session.journal_id]
        sessions_by_class.setdefault(journal.class_id, []).append(session)

    result_rows = []
    day_count = (end_date - start_date).days + 1
    for classroom in classrooms:
        scheduled_slots = db.query(ScheduleSlot).filter(
            ScheduleSlot.class_id == classroom.id,
            ScheduleSlot.slot_type == "LESSON",
            ScheduleSlot.is_active.is_(True),
        ).all()
        scheduled_by_weekday = {}
        for slot in scheduled_slots:
            scheduled_by_weekday[slot.day_of_week] = (
                scheduled_by_weekday.get(slot.day_of_week, 0) + 1
            )
        scheduled_jp = 0
        for offset in range(day_count):
            current_day = start_date + timedelta(days=offset)
            scheduled_jp += scheduled_by_weekday.get(current_day.strftime("%A"), 0)

        class_journals = journal_by_class.get(classroom.id, [])
        class_sessions = sessions_by_class.get(classroom.id, [])
        class_session_ids = {item.id for item in class_sessions}
        jp_taught = sum(
            1 for link in links
            if link.session_id in class_session_ids and link.slot_id in slot_by_id
        )
        status_counts = {
            "DRAFT": 0, "SUBMITTED": 0, "RESUBMITTED": 0,
            "REVISION_REQUIRED": 0, "APPROVED": 0, "REJECTED": 0,
        }
        for journal in class_journals:
            if journal.status in status_counts:
                status_counts[journal.status] += 1

        result_rows.append({
            "class_id": classroom.id,
            "class_name": classroom.name,
            "scheduled_jp": scheduled_jp,
            "recorded_jp": jp_taught,
            "implementation_rate": round(jp_taught / scheduled_jp * 100, 1)
            if scheduled_jp else None,
            "journals": len(class_journals),
            "sessions": len(class_sessions),
            "submitted": status_counts["SUBMITTED"] + status_counts["RESUBMITTED"]
            + status_counts["REVISION_REQUIRED"] + status_counts["APPROVED"]
            + status_counts["REJECTED"],
            "approved": status_counts["APPROVED"],
            "status_counts": status_counts,
        })

    return {
        "start_date": start_date,
        "end_date": end_date,
        "class_count": len(classrooms),
        "scheduled_jp": sum(row["scheduled_jp"] for row in result_rows),
        "recorded_jp": sum(row["recorded_jp"] for row in result_rows),
        "journals": sum(row["journals"] for row in result_rows),
        "sessions": sum(row["sessions"] for row in result_rows),
        "attendance_counts": attendance_counts,
        "classes": result_rows,
        "schedule_note": (
            "JP terjadwal dihitung dari jadwal mingguan yang aktif pada rentang tanggal. "
            "Hari libur dan perubahan jadwal khusus belum dikurangi."
        ),
    }


@app.get(
    "/reports/kbm-implementation",
    tags=["Reports"],
    dependencies=[Depends(require_roles("admin"))],
)
def get_kbm_implementation_report(
    start_date: date,
    end_date: date,
    class_id: int | None = None,
    db: Session = Depends(get_db),
):
    return build_kbm_implementation_report(db, start_date, end_date, class_id)


@app.get(
    "/reports/kbm-implementation.csv",
    tags=["Reports"],
    dependencies=[Depends(require_roles("admin"))],
)
def export_kbm_implementation_csv(
    start_date: date,
    end_date: date,
    class_id: int | None = None,
    db: Session = Depends(get_db),
):
    report = build_kbm_implementation_report(db, start_date, end_date, class_id)
    output = StringIO()
    writer = csv.writer(output)
    writer.writerow([
        "Kelas", "JP Terjadwal", "JP Tercatat", "Persentase Pelaksanaan",
        "Jumlah Jurnal", "Jumlah Sesi", "Jurnal Disubmit", "Jurnal Disetujui",
    ])
    for item in report["classes"]:
        writer.writerow([
            item["class_name"], item["scheduled_jp"], item["recorded_jp"],
            item["implementation_rate"], item["journals"], item["sessions"],
            item["submitted"], item["approved"],
        ])
    filename = f"rekap_kbm_{start_date}_{end_date}.csv"
    return Response(
        content="\ufeff" + output.getvalue(),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@app.get(
    "/reports/kbm-implementation.xlsx",
    tags=["Reports"],
    dependencies=[Depends(require_roles("admin"))],
)
def export_kbm_implementation_xlsx(
    start_date: date,
    end_date: date,
    class_id: int | None = None,
    db: Session = Depends(get_db),
):
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill

    report = build_kbm_implementation_report(db, start_date, end_date, class_id)
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Rekap KBM"
    sheet.append(["REKAP PELAKSANAAN KBM"])
    sheet.append([f"Periode: {start_date} s.d. {end_date}"])
    sheet.append([])
    sheet.append([
        "Kelas", "JP Terjadwal", "JP Tercatat", "Pelaksanaan (%)",
        "Jumlah Jurnal", "Jumlah Sesi", "Jurnal Disubmit", "Jurnal Disetujui",
    ])
    for item in report["classes"]:
        sheet.append([
            item["class_name"], item["scheduled_jp"], item["recorded_jp"],
            item["implementation_rate"], item["journals"], item["sessions"],
            item["submitted"], item["approved"],
        ])
    sheet.append([])
    sheet.append(["Total kelas", report["class_count"]])
    sheet.append(["Total JP terjadwal", report["scheduled_jp"]])
    sheet.append(["Total JP tercatat", report["recorded_jp"]])
    sheet.append(["Total jurnal", report["journals"]])
    sheet.append(["Total sesi", report["sessions"]])
    sheet.append([])
    sheet.append([report["schedule_note"]])
    sheet.freeze_panes = "A5"
    sheet.auto_filter.ref = f"A4:H{4 + len(report['classes'])}"
    for cell in sheet[4]:
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor="24527A")
        cell.alignment = Alignment(horizontal="center")
    for column, width in {
        "A": 24, "B": 16, "C": 16, "D": 20,
        "E": 16, "F": 14, "G": 18, "H": 18,
    }.items():
        sheet.column_dimensions[column].width = width
    output = BytesIO()
    workbook.save(output)
    filename = f"rekap_kbm_{start_date}_{end_date}.xlsx"
    return Response(
        content=output.getvalue(),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@app.get(
    "/reports/kbm-implementation.pdf",
    tags=["Reports"],
    dependencies=[Depends(require_roles("admin"))],
)
def export_kbm_implementation_pdf(
    start_date: date,
    end_date: date,
    class_id: int | None = None,
    db: Session = Depends(get_db),
):
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.lib.units import mm
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    report = build_kbm_implementation_report(db, start_date, end_date, class_id)
    output = BytesIO()
    document = SimpleDocTemplate(
        output, pagesize=landscape(A4),
        rightMargin=12 * mm, leftMargin=12 * mm,
        topMargin=12 * mm, bottomMargin=12 * mm,
    )
    styles = getSampleStyleSheet()
    elements = [
        Paragraph("Rekap Pelaksanaan KBM", styles["Title"]),
        Paragraph(f"Periode: {start_date} s.d. {end_date}", styles["Normal"]),
        Spacer(1, 8 * mm),
    ]
    table_data = [[
        "Kelas", "JP Jadwal", "JP Tercatat", "Pelaksanaan",
        "Jurnal", "Sesi", "Disubmit", "Disetujui",
    ]]
    for item in report["classes"]:
        rate = (
            f"{item['implementation_rate']}%"
            if item["implementation_rate"] is not None else "-"
        )
        table_data.append([
            item["class_name"], item["scheduled_jp"], item["recorded_jp"],
            rate, item["journals"], item["sessions"], item["submitted"],
            item["approved"],
        ])
    table = Table(table_data, repeatRows=1, hAlign="LEFT")
    table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#24527A")),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ("GRID", (0, 0), (-1, -1), 0.4, colors.grey),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#EEF3F7")]),
        ("ALIGN", (1, 1), (-1, -1), "CENTER"),
        ("FONTSIZE", (0, 0), (-1, -1), 8),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
        ("TOPPADDING", (0, 0), (-1, -1), 6),
    ]))
    elements.extend([
        table,
        Spacer(1, 6 * mm),
        Paragraph(
            f"Total kelas: {report['class_count']} | "
            f"JP terjadwal: {report['scheduled_jp']} | "
            f"JP tercatat: {report['recorded_jp']} | "
            f"Jurnal: {report['journals']} | Sesi: {report['sessions']}",
            styles["Normal"],
        ),
        Spacer(1, 3 * mm),
        Paragraph(report["schedule_note"], styles["Italic"]),
    ])
    document.build(elements)
    filename = f"rekap_kbm_{start_date}_{end_date}.pdf"
    return Response(
        content=output.getvalue(),
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@app.get(
    "/reports/class-attendance-matrix",
    tags=["Reports"],
    dependencies=[Depends(require_roles("admin"))],
)
def get_class_attendance_matrix(
    class_id: int,
    start_date: date,
    end_date: date,
    db: Session = Depends(get_db),
):
    if end_date < start_date or (end_date - start_date).days > 366:
        raise HTTPException(status_code=422, detail="Rentang tanggal tidak valid (maksimal 366 hari).")
    classroom = db.query(Classroom).filter(Classroom.id == class_id).first()
    if classroom is None:
        raise HTTPException(status_code=404, detail="Kelas tidak ditemukan.")

    roster = db.query(ClassRosterNumber).filter(
        ClassRosterNumber.class_id == class_id,
        ClassRosterNumber.is_active.is_(True),
    ).order_by(ClassRosterNumber.attendance_number).all()
    dates = [
        start_date.fromordinal(start_date.toordinal() + offset)
        for offset in range((end_date - start_date).days + 1)
    ]
    journals = db.query(DailyJournal).filter(
        DailyJournal.class_id == class_id,
        DailyJournal.journal_date >= start_date,
        DailyJournal.journal_date <= end_date,
    ).all()
    journal_by_id = {item.id: item.journal_date for item in journals}
    sessions = db.query(JournalSession).filter(
        JournalSession.journal_id.in_(journal_by_id.keys())
    ).all() if journal_by_id else []
    session_ids = [item.id for item in sessions]
    records = db.query(ClassAttendanceRecord).filter(
        ClassAttendanceRecord.class_id == class_id,
        ClassAttendanceRecord.session_id.in_(session_ids),
    ).all() if session_ids else []

    # Jika seorang nomor memiliki beberapa JP dalam sehari, tampilkan status
    # non-hadir yang paling informatif; selain itu H jika semua catatan hadir.
    priority = {"ABSENT": 5, "SICK": 4, "DISPENSED": 3, "PERMITTED": 2, "PRESENT": 1}
    date_by_session = {item.id: journal_by_id[item.journal_id] for item in sessions}
    status_by_cell = {}
    for record in records:
        cell = (date_by_session[record.session_id], record.attendance_number)
        previous = status_by_cell.get(cell)
        if previous is None or priority.get(record.attendance_status, 0) > priority.get(previous, 0):
            status_by_cell[cell] = record.attendance_status

    code = {"PRESENT": "H", "SICK": "S", "PERMITTED": "I", "DISPENSED": "D", "ABSENT": "A"}
    return {
        "class_id": classroom.id,
        "class_name": classroom.name,
        "start_date": start_date,
        "end_date": end_date,
        "dates": dates,
        "attendance_numbers": [
            {
                "attendance_number": row.attendance_number,
                "days": {
                    day.isoformat(): code.get(status_by_cell.get((day, row.attendance_number)), "-")
                    for day in dates
                },
            }
            for row in roster
        ],
        "legend": {"H": "Hadir", "S": "Sakit", "I": "Izin", "D": "Dispensasi", "A": "Alpa", "-": "Belum ada catatan"},
    }


@app.get(
    "/reports/class-attendance-matrix.xlsx",
    tags=["Reports"],
    dependencies=[Depends(require_roles("admin"))],
)
def export_class_attendance_matrix_xlsx(
    class_id: int,
    start_date: date,
    end_date: date,
    db: Session = Depends(get_db),
):
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill

    report = get_class_attendance_matrix(class_id, start_date, end_date, db)
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Rekap Absensi"
    sheet.append(["REKAP ABSENSI KELAS"])
    sheet.append([f"Kelas: {report['class_name']}"])
    sheet.append([f"Periode: {start_date} s.d. {end_date}"])
    sheet.append([])
    sheet.append(["No. Absen"] + [day.strftime("%d-%m-%Y") for day in report["dates"]])
    for item in report["attendance_numbers"]:
        sheet.append([
            item["attendance_number"],
            *[item["days"][day.isoformat()] for day in report["dates"]],
        ])
    attendance_last_row = sheet.max_row

    last_column = max(1, len(report["dates"]) + 1)
    sheet.merge_cells(start_row=1, start_column=1, end_row=1, end_column=last_column)
    sheet.cell(row=1, column=1).font = Font(bold=True, size=16)
    for cell in sheet[5]:
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor="34495E")
        cell.alignment = Alignment(horizontal="center")
    for row in sheet.iter_rows(min_row=6, max_row=sheet.max_row):
        for cell in row:
            cell.alignment = Alignment(horizontal="center")
    sheet.column_dimensions["A"].width = 14
    for column in range(2, last_column + 1):
        sheet.column_dimensions[sheet.cell(row=5, column=column).column_letter].width = 13
    legend_row = sheet.max_row + 2
    sheet.cell(row=legend_row, column=1, value="Keterangan")
    sheet.cell(row=legend_row, column=1).font = Font(bold=True)
    for offset, (code, label) in enumerate(report["legend"].items(), start=1):
        sheet.cell(row=legend_row + offset, column=1, value=code)
        sheet.cell(row=legend_row + offset, column=2, value=label)
    sheet.freeze_panes = "B6"
    if attendance_last_row >= 6:
        sheet.auto_filter.ref = f"A5:{sheet.cell(row=attendance_last_row, column=last_column).coordinate}"

    output = BytesIO()
    workbook.save(output)
    filename = f"rekap_absensi_{class_id}_{start_date}_{end_date}.xlsx"
    return Response(
        content=output.getvalue(),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@app.get(
    "/reports/class-attendance-matrix.pdf",
    tags=["Reports"],
    dependencies=[Depends(require_roles("admin"))],
)
def export_class_attendance_matrix_pdf(
    class_id: int,
    start_date: date,
    end_date: date,
    db: Session = Depends(get_db),
):
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.lib.units import mm
    from reportlab.platypus import LongTable, Paragraph, SimpleDocTemplate, Spacer, TableStyle

    report = get_class_attendance_matrix(class_id, start_date, end_date, db)
    output = BytesIO()
    document = SimpleDocTemplate(
        output, pagesize=landscape(A4),
        rightMargin=8 * mm, leftMargin=8 * mm,
        topMargin=10 * mm, bottomMargin=10 * mm,
    )
    styles = getSampleStyleSheet()
    elements = [
        Paragraph("Rekap Absensi Kelas", styles["Title"]),
        Paragraph(f"Kelas: {report['class_name']}", styles["Normal"]),
        Paragraph(f"Periode: {start_date} s.d. {end_date}", styles["Normal"]),
        Spacer(1, 5 * mm),
    ]
    # Pecah kolom tanggal menjadi blok maksimal 28 hari agar PDF tetap terbaca.
    for chunk_start in range(0, len(report["dates"]), 28):
        chunk_dates = report["dates"][chunk_start:chunk_start + 28]
        data = [["No. Absen"] + [day.strftime("%d-%m-%Y") for day in chunk_dates]]
        for item in report["attendance_numbers"]:
            data.append([
                str(item["attendance_number"]),
                *[item["days"][day.isoformat()] for day in chunk_dates],
            ])
        elements.append(Paragraph(
            f"Tanggal {chunk_dates[0].strftime('%d-%m-%Y')} s.d. {chunk_dates[-1].strftime('%d-%m-%Y')}",
            styles["Heading3"],
        ))
        table = LongTable(data, repeatRows=1, hAlign="LEFT")
        table.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#34495E")),
            ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
            ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
            ("FONTSIZE", (0, 0), (-1, -1), 7),
            ("ALIGN", (0, 0), (-1, -1), "CENTER"),
            ("GRID", (0, 0), (-1, -1), 0.35, colors.grey),
            ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#EEF2F5")]),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
            ("TOPPADDING", (0, 0), (-1, -1), 4),
        ]))
        elements.append(table)
        elements.append(Spacer(1, 4 * mm))
    legend_text = " | ".join(f"{code}: {label}" for code, label in report["legend"].items())
    elements.append(Paragraph(legend_text, styles["Normal"]))
    document.build(elements)
    filename = f"rekap_absensi_{class_id}_{start_date}_{end_date}.pdf"
    return Response(
        content=output.getvalue(),
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@app.get(
    "/reports/attendance",
    response_model=AttendanceReportResponse,
    tags=["Reports"],
    dependencies=[Depends(require_roles("admin"))],
)
def get_attendance_report(
    class_id: int,
    start_date: date,
    end_date: date,
    db: Session = Depends(get_db),
):
    return build_attendance_report(db, class_id, start_date, end_date)


@app.get(
    "/reports/attendance.csv",
    tags=["Reports"],
    dependencies=[Depends(require_roles("admin"))],
)
def export_attendance_report(
    class_id: int,
    start_date: date,
    end_date: date,
    db: Session = Depends(get_db),
):
    report = build_attendance_report(db, class_id, start_date, end_date)
    output = StringIO()
    writer = csv.writer(output)
    writer.writerow(["NIS", "Nama Siswa", "Hadir", "Sakit", "Izin", "Alpa", "Total"])
    for student in report.students:
        writer.writerow([
            student.nis, student.full_name, student.present,
            student.sick, student.permitted, student.absent, student.total,
        ])
    filename = f"absensi_kelas_{class_id}_{start_date}_{end_date}.csv"
    return Response(
        content=output.getvalue(),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@app.get(
    "/audit-logs",
    response_model=list[AuditLogResponse],
    tags=["Audit Logs"],
    dependencies=[Depends(require_roles("admin"))],
)
def get_audit_logs(
    journal_id: int | None = None,
    actor_user_id: int | None = None,
    limit: int = 100,
    db: Session = Depends(get_db),
):
    if limit < 1 or limit > 200:
        raise HTTPException(status_code=422, detail="Limit harus antara 1 sampai 200.")
    query = db.query(AuditLog, User).outerjoin(
        User, AuditLog.actor_user_id == User.id
    )
    if journal_id is not None:
        query = query.filter(
            AuditLog.target_type == "DailyJournal",
            AuditLog.target_id == journal_id,
        )
    if actor_user_id is not None:
        query = query.filter(AuditLog.actor_user_id == actor_user_id)
    rows = query.order_by(AuditLog.created_at.desc(), AuditLog.id.desc()).limit(limit).all()
    return [
        AuditLogResponse(
            id=log.id,
            actor_user_id=log.actor_user_id,
            actor_name=user.full_name if user else None,
            action=log.action,
            target_type=log.target_type,
            target_id=log.target_id,
            details=log.details,
            created_at=log.created_at,
        )
        for log, user in rows
    ]


@app.get(
    "/notifications",
    response_model=list[NotificationResponse],
    tags=["Notifications"],
    dependencies=[Depends(get_current_user)])
def get_notifications(
    user_id: int,
    unread_only: bool = False,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    if current_user.id != user_id:
        raise HTTPException(status_code=403, detail="Notifikasi hanya dapat dilihat oleh pemilik akun.")
    user = db.query(User).filter(User.id == user_id).first()
    if user is None or not user.is_active:
        raise HTTPException(status_code=404, detail="Pengguna tidak ditemukan atau tidak aktif.")

    query = db.query(Notification).filter(Notification.recipient_user_id == user_id)
    if unread_only:
        query = query.filter(Notification.is_read.is_(False))
    return query.order_by(Notification.created_at.desc(), Notification.id.desc()).all()


@app.put(
    "/notifications/{notification_id}/read",
    response_model=NotificationResponse,
    tags=["Notifications"],
    dependencies=[Depends(get_current_user)])
def mark_notification_as_read(
    notification_id: int,
    user_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    if current_user.id != user_id:
        raise HTTPException(status_code=403, detail="Token login harus milik penerima notifikasi.")
    notification = db.query(Notification).filter(Notification.id == notification_id).first()
    if notification is None:
        raise HTTPException(status_code=404, detail="Notifikasi tidak ditemukan.")
    if notification.recipient_user_id != user_id:
        raise HTTPException(status_code=403, detail="Notifikasi ini bukan milik pengguna tersebut.")
    notification.is_read = True
    db.commit()
    db.refresh(notification)
    return notification



@app.get(
    "/dashboard/classes/{class_id}",
    response_model=ClassDashboardResponse,
    tags=["Dashboard"],
    dependencies=[Depends(get_current_user)])
def get_class_dashboard(
    class_id: int,
    report_date: date | None = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    selected_date = report_date or date.today()
    classroom = db.query(Classroom).filter(Classroom.id == class_id).first()
    if classroom is None:
        raise HTTPException(status_code=404, detail="Kelas tidak ditemukan.")

    journal = db.query(DailyJournal).filter(
        DailyJournal.class_id == class_id,
        DailyJournal.journal_date == selected_date,
    ).first()
    if journal is not None:
        ensure_journal_access(db, journal, current_user)
    elif current_user.role == "class_officer":
        assigned = db.query(ClassOfficerPeriod.id).filter(
            ClassOfficerPeriod.class_id == class_id,
            ClassOfficerPeriod.user_id == int(current_user.id),
            ClassOfficerPeriod.start_date <= selected_date,
            (ClassOfficerPeriod.end_date.is_(None))
            | (ClassOfficerPeriod.end_date >= selected_date),
        ).first()
        if assigned is None:
            raise HTTPException(status_code=403, detail="Anda tidak memiliki akses ke kelas ini.")
    elif current_user.role == "teacher":
        is_scheduled = db.query(ScheduleTeacherAssignment.slot_id).join(
            ScheduleSlot, ScheduleSlot.id == ScheduleTeacherAssignment.slot_id
        ).filter(
            ScheduleTeacherAssignment.teacher_id == int(current_user.id),
            ScheduleSlot.class_id == class_id,
            ScheduleSlot.day_of_week == selected_date.strftime("%A"),
            ScheduleSlot.is_active.is_(True),
        ).first()
        is_duty = db.query(DutyRoster.id).filter(
            DutyRoster.teacher_user_id == int(current_user.id),
            DutyRoster.duty_date == selected_date,
        ).first()
        if not is_scheduled and not is_duty:
            raise HTTPException(status_code=403, detail="Anda tidak memiliki akses ke kelas ini.")
    elif current_user.role != "admin":
        raise HTTPException(status_code=403, detail="Role tidak memiliki akses ke dashboard kelas.")
    attendance_statuses = ["PRESENT", "SICK", "PERMITTED", "DISPENSED", "ABSENT"]
    total_counts = {name: 0 for name in attendance_statuses}
    session_results = []
    reviews = []

    if journal is not None:
        sessions = db.query(JournalSession).filter(
            JournalSession.journal_id == journal.id
        ).order_by(JournalSession.actual_start_time).all()

        for session in sessions:
            subject = db.query(Subject).filter(Subject.id == session.subject_id).first()
            teacher = db.query(User).filter(User.id == session.teacher_id).first()
            links = db.query(JournalSessionSlot).filter(
                JournalSessionSlot.session_id == session.id
            ).all()
            slots = [
                db.query(ScheduleSlot).filter(ScheduleSlot.id == link.slot_id).first()
                for link in links
            ]
            slots.sort(key=lambda slot: slot.slot_order)
            records = db.query(ClassAttendanceRecord).filter(
                ClassAttendanceRecord.session_id == session.id
            ).all()
            if not records:
                records = db.query(AttendanceRecord).filter(
                    AttendanceRecord.session_id == session.id
                ).all()
            counts = {name: 0 for name in attendance_statuses}
            for record in records:
                if record.attendance_status in counts:
                    counts[record.attendance_status] += 1
                    total_counts[record.attendance_status] += 1

            session_results.append(ClassDashboardSessionResponse(
                session_id=session.id,
                subject_name=subject.name,
                teacher_id=teacher.id,
                teacher_name=teacher.full_name,
                jp_numbers=[slot.jp_number for slot in slots],
                material=session.material,
                actual_start_time=session.actual_start_time,
                actual_end_time=session.actual_end_time,
                attendance_counts=counts,
            ))

        review_rows = db.query(JournalReview).filter(
            JournalReview.journal_id == journal.id
        ).order_by(JournalReview.reviewed_at, JournalReview.id).all()
        for review in review_rows:
            reviewer = db.query(User).filter(User.id == review.reviewer_user_id).first()
            reviews.append(ClassDashboardReviewResponse(
                decision=review.decision,
                reviewer_name=reviewer.full_name,
                notes=review.notes,
                reviewed_at=review.reviewed_at,
            ))

    return ClassDashboardResponse(
        report_date=selected_date,
        class_id=classroom.id,
        class_name=classroom.name,
        journal_id=journal.id if journal else None,
        journal_status=journal.status if journal else "MISSING",
        total_sessions=len(session_results),
        attendance_counts=total_counts,
        sessions=session_results,
        reviews=reviews,
    )
