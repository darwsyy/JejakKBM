"""Import/export Excel untuk editor jadwal mingguan."""

from datetime import datetime, time
from io import BytesIO

from openpyxl import Workbook, load_workbook


HEADERS = [
    "ID Slot",
    "Hari",
    "Urutan Slot",
    "Nomor JP",
    "Mulai",
    "Selesai",
    "Jenis",
    "Mata Pelajaran",
    "Username Guru",
]


def export_schedule_xlsx(class_id, class_name, slots, subjects, teachers):
    """Build an editable weekly schedule workbook and return its bytes."""
    subject_names = {item["id"]: item["name"] for item in subjects}
    teacher_usernames = {item["id"]: item["username"] for item in teachers}

    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Jadwal"
    sheet.append(["Kelas ID", class_id])
    sheet.append(["Nama Kelas", class_name])
    sheet.append([])
    sheet.append(HEADERS)

    for slot in sorted(
        slots,
        key=lambda item: (item["day_of_week"], item["slot_order"]),
    ):
        sheet.append([
            slot.get("id"),
            slot["day_of_week"],
            slot["slot_order"],
            slot.get("jp_number"),
            slot["start_time"],
            slot["end_time"],
            slot["slot_type"],
            subject_names.get(slot.get("subject_id"), ""),
            teacher_usernames.get(slot.get("teacher_id"), ""),
        ])

    sheet.freeze_panes = "A5"
    sheet.auto_filter.ref = f"A4:I{max(4, sheet.max_row)}"
    for column, width in {
        "A": 12, "B": 16, "C": 14, "D": 12, "E": 12,
        "F": 12, "G": 20, "H": 28, "I": 24,
    }.items():
        sheet.column_dimensions[column].width = width

    output = BytesIO()
    workbook.save(output)
    return output.getvalue()


def import_schedule_xlsx(content, expected_class_id, subjects, teachers):
    """Read a workbook into slot dictionaries without writing to the database."""
    workbook = load_workbook(BytesIO(content), data_only=True, read_only=True)
    if "Jadwal" not in workbook.sheetnames:
        raise ValueError("File Excel harus memiliki sheet bernama 'Jadwal'.")
    sheet = workbook["Jadwal"]

    if sheet["A1"].value != "Kelas ID":
        raise ValueError("Format Excel tidak dikenali. Gunakan file ekspor JejakKBM.")
    try:
        workbook_class_id = int(sheet["B1"].value)
    except (TypeError, ValueError):
        raise ValueError("Metadata ID kelas pada file Excel tidak valid.")
    if workbook_class_id != int(expected_class_id):
        raise ValueError(
            f"File ini untuk kelas ID {workbook_class_id}, bukan kelas yang dipilih."
        )

    headers = [cell.value for cell in sheet[4]]
    if headers[:len(HEADERS)] != HEADERS:
        raise ValueError("Kolom Excel tidak sesuai template jadwal JejakKBM.")

    subject_ids = {item["name"].strip().casefold(): item["id"] for item in subjects}
    teacher_ids = {item["username"].strip().casefold(): item["id"] for item in teachers}
    teacher_names = {item["id"]: item["full_name"] for item in teachers}
    subject_names = {item["id"]: item["name"] for item in subjects}

    def parse_time(value, row_number):
        if isinstance(value, datetime):
            return value.strftime("%H:%M")
        if isinstance(value, time):
            return value.strftime("%H:%M")
        text = str(value or "").strip()
        if len(text) == 8 and text.endswith(":00"):
            text = text[:5]
        if len(text) != 5 or text[2] != ":":
            raise ValueError(f"Baris {row_number}: format waktu harus HH:MM.")
        return text

    result = []
    for row_number, row in enumerate(
        sheet.iter_rows(min_row=5, values_only=True), start=5
    ):
        if not any(value is not None for value in row):
            continue
        values = list(row) + [None] * (len(HEADERS) - len(row))
        slot_id, day, order, jp, start, end, slot_type, subject_name, teacher_username = values[:9]
        try:
            slot_id = int(slot_id) if slot_id not in (None, "") else None
            order = int(order)
            jp = int(jp) if jp not in (None, "") else None
        except (TypeError, ValueError):
            raise ValueError(f"Baris {row_number}: ID, urutan, dan JP harus berupa angka.")
        subject_key = str(subject_name or "").strip().casefold()
        teacher_key = str(teacher_username or "").strip().casefold()
        subject_id = subject_ids.get(subject_key) if subject_key else None
        teacher_id = teacher_ids.get(teacher_key) if teacher_key else None
        if subject_key and subject_id is None:
            raise ValueError(f"Baris {row_number}: mata pelajaran '{subject_name}' tidak ditemukan.")
        if teacher_key and teacher_id is None:
            raise ValueError(f"Baris {row_number}: username guru '{teacher_username}' tidak ditemukan.")

        result.append({
            "id": slot_id,
            "day_of_week": str(day or "").strip(),
            "slot_order": order,
            "jp_number": jp,
            "start_time": parse_time(start, row_number),
            "end_time": parse_time(end, row_number),
            "slot_type": str(slot_type or "").strip(),
            "subject_id": subject_id,
            "subject_name": subject_names.get(subject_id),
            "teacher_id": teacher_id,
            "teacher_name": teacher_names.get(teacher_id),
            "_draft_key": f"excel-{row_number}",
        })

    return result
