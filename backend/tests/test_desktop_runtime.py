import sqlite3

from desktop_runtime import (
    _load_or_create_secret,
    get_user_data_dir,
    migrate_legacy_database,
)


def test_user_data_directory_uses_local_app_data():
    path = get_user_data_dir({"LOCALAPPDATA": r"C:\Users\Tester\AppData\Local"})

    assert str(path).endswith(r"AppData\Local\JejakKBM")


def test_database_migration_copies_existing_project_data_without_changing_source(tmp_path):
    project_root = tmp_path / "project"
    data_dir = tmp_path / "user-data"
    project_root.mkdir()
    source = project_root / "jejak_kbm.db"

    with sqlite3.connect(source) as connection:
        connection.execute("CREATE TABLE sample (value TEXT)")
        connection.execute("INSERT INTO sample VALUES ('preserved')")

    migrated = migrate_legacy_database(data_dir, project_root)

    assert migrated.exists()
    with sqlite3.connect(migrated) as connection:
        assert connection.execute("SELECT value FROM sample").fetchone() == (
            "preserved",
        )
    with sqlite3.connect(source) as connection:
        assert connection.execute("SELECT value FROM sample").fetchone() == (
            "preserved",
        )


def test_database_migration_never_overwrites_existing_user_database(tmp_path):
    project_root = tmp_path / "project"
    data_dir = tmp_path / "user-data"
    project_root.mkdir()
    data_dir.mkdir()
    source = project_root / "jejak_kbm.db"
    target = data_dir / "jejak_kbm.db"

    with sqlite3.connect(source) as connection:
        connection.execute("CREATE TABLE sample (value TEXT)")
        connection.execute("INSERT INTO sample VALUES ('old')")

    with sqlite3.connect(target) as connection:
        connection.execute("CREATE TABLE sample (value TEXT)")
        connection.execute("INSERT INTO sample VALUES ('new')")

    assert migrate_legacy_database(data_dir, project_root) == target
    with sqlite3.connect(target) as connection:
        assert connection.execute("SELECT value FROM sample").fetchone() == (
            "new",
        )


def test_frozen_app_migrates_database_from_project_root(tmp_path, monkeypatch):
    project_root = tmp_path / "project"
    executable_dir = project_root / "dist" / "JejakKBM"
    data_dir = tmp_path / "user-data"
    executable_dir.mkdir(parents=True)
    source = project_root / "jejak_kbm.db"

    with sqlite3.connect(source) as connection:
        connection.execute("CREATE TABLE sample (value TEXT)")
        connection.execute("INSERT INTO sample VALUES ('legacy')")

    import desktop_runtime

    monkeypatch.setattr(desktop_runtime.sys, "frozen", True, raising=False)
    monkeypatch.setattr(
        desktop_runtime.sys,
        "executable",
        str(executable_dir / "JejakKBM.exe"),
    )

    migrated = migrate_legacy_database(data_dir)

    with sqlite3.connect(migrated) as connection:
        assert connection.execute("SELECT value FROM sample").fetchone() == (
            "legacy",
        )


def test_secret_is_stable_and_at_least_32_characters(tmp_path):
    secret_path = tmp_path / ".secret_key"

    first = _load_or_create_secret(secret_path)
    second = _load_or_create_secret(secret_path)

    assert len(first) >= 32
    assert second == first
