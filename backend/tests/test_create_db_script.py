import os
import sqlite3
import subprocess
import sys
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[2]


def test_create_db_preserves_unmapped_legacy_table(tmp_path):
    database_path = tmp_path / "legacy.db"
    with sqlite3.connect(database_path) as connection:
        connection.execute(
            "CREATE TABLE teacher_absence_reports "
            "(id INTEGER PRIMARY KEY, note TEXT NOT NULL)"
        )
        connection.execute(
            "INSERT INTO teacher_absence_reports (note) VALUES (?)",
            ("keep historical record",),
        )

    environment = os.environ.copy()
    environment["JEJAKKBM_DATABASE_PATH"] = str(database_path)
    environment["PYTHONPATH"] = str(PROJECT_ROOT / "backend")

    subprocess.run(
        [sys.executable, str(PROJECT_ROOT / "backend" / "create_db.py")],
        cwd=PROJECT_ROOT,
        env=environment,
        check=True,
        capture_output=True,
        text=True,
    )

    with sqlite3.connect(database_path) as connection:
        row = connection.execute(
            "SELECT note FROM teacher_absence_reports WHERE id = 1"
        ).fetchone()

    assert row == ("keep historical record",)
