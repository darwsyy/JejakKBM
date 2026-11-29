from pathlib import Path

from app.database import DATABASE_PATH, engine


def test_database_path_is_project_root_database():
    project_root = Path(__file__).resolve().parents[2]
    expected_path = (project_root / "jejak_kbm.db").resolve()

    assert Path(DATABASE_PATH).resolve() == expected_path
    assert Path(engine.url.database).resolve() == expected_path
