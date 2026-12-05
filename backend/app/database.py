import os
from pathlib import Path

from sqlalchemy import create_engine, event
from sqlalchemy.orm import DeclarativeBase, sessionmaker

# Path default tetap di root proyek untuk pengembangan. Aplikasi desktop dapat
# mengarahkan database ke direktori data pengguna melalui environment variable.
PROJECT_ROOT = Path(__file__).resolve().parents[2]
DATABASE_PATH = Path(
    os.getenv("JEJAKKBM_DATABASE_PATH", str(PROJECT_ROOT / "jejak_kbm.db"))
).expanduser().resolve()
DATABASE_PATH.parent.mkdir(parents=True, exist_ok=True)
DATABASE_URL = f"sqlite:///{DATABASE_PATH.as_posix()}"

engine = create_engine(
    DATABASE_URL,
    connect_args={"check_same_thread": False},
)


@event.listens_for(engine, "connect")
def configure_sqlite_connection(connection, _record):
    """Aktifkan relasi dan WAL agar banyak client dapat membaca/menulis aman."""
    cursor = connection.cursor()
    cursor.execute("PRAGMA foreign_keys=ON")
    cursor.execute("PRAGMA journal_mode=WAL")
    cursor.execute("PRAGMA busy_timeout=5000")
    cursor.execute("PRAGMA synchronous=NORMAL")
    cursor.close()


SessionLocal = sessionmaker(
    bind=engine,
    autoflush=False,
    autocommit=False,
)


class Base(DeclarativeBase):
    pass


def get_db():
    """Membuka koneksi database untuk satu request API."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
