"""Menyiapkan runtime JejakKBM: standalone, client server pusat, atau server."""

from __future__ import annotations

import ctypes
import logging
import os
import secrets
import socket
import sqlite3
import sys
import threading
import time
import traceback
from pathlib import Path

import httpx


APP_NAME = "JejakKBM"


def get_user_data_dir(environment: dict[str, str] | None = None) -> Path:
    """Direktori data persisten per pengguna Windows."""
    env = os.environ if environment is None else environment
    local_app_data = env.get("LOCALAPPDATA")
    base = Path(local_app_data) if local_app_data else Path.home() / "AppData" / "Local"
    return base / APP_NAME


def migrate_legacy_database(
    data_dir: Path,
    project_root: Path | None = None,
) -> Path:
    """Salin database proyek ke direktori pengguna hanya jika target belum ada."""
    target = data_dir / "jejak_kbm.db"
    if target.exists():
        return target

    if project_root is not None:
        source_candidates = [project_root / "jejak_kbm.db"]
    elif getattr(sys, "frozen", False):
        executable_path = Path(sys.executable).resolve()
        source_candidates = [
            executable_path.parents[2] / "jejak_kbm.db",
            Path.cwd() / "jejak_kbm.db",
        ]
    else:
        source_candidates = [Path(__file__).resolve().parent / "jejak_kbm.db"]

    source = next((candidate for candidate in source_candidates if candidate.is_file()), None)
    if source is None:
        return target

    data_dir.mkdir(parents=True, exist_ok=True)
    source_connection = sqlite3.connect(source)
    target_connection = sqlite3.connect(target)
    try:
        source_connection.backup(target_connection)
    except Exception:
        target_connection.close()
        target.unlink(missing_ok=True)
        raise
    finally:
        source_connection.close()
        target_connection.close()
    return target


def _load_or_create_secret(secret_path: Path) -> str:
    if secret_path.exists():
        secret = secret_path.read_text(encoding="utf-8").strip()
        if len(secret) >= 32:
            return secret

    secret_path.parent.mkdir(parents=True, exist_ok=True)
    secret = secrets.token_urlsafe(48)
    temporary_path = secret_path.with_suffix(".tmp")
    temporary_path.write_text(secret, encoding="utf-8")
    temporary_path.replace(secret_path)
    return secret


def _configure_logging(data_path: Path) -> None:
    logging.basicConfig(
        filename=data_path / "launcher.log",
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
        encoding="utf-8",
    )


def prepare_runtime(data_dir: Path | None = None) -> Path:
    """Siapkan database, secret, dan log untuk mode standalone."""
    data_path = Path(data_dir) if data_dir else get_user_data_dir()
    data_path.mkdir(parents=True, exist_ok=True)
    database_path = migrate_legacy_database(data_path)

    os.environ["JEJAKKBM_DATABASE_PATH"] = str(database_path)
    os.environ["JEJAKKBM_ENV"] = "production"
    os.environ["JEJAKKBM_SECRET_KEY"] = _load_or_create_secret(
        data_path / ".secret_key"
    )

    _configure_logging(data_path)
    logging.info("Menyiapkan runtime JejakKBM (standalone).")
    return data_path


def prepare_client_runtime(api_url: str | None = None) -> Path:
    """Siapkan log dan alamat server untuk client tanpa backend lokal."""
    data_path = get_user_data_dir()
    data_path.mkdir(parents=True, exist_ok=True)
    _configure_logging(data_path)

    from frontend.api import load_saved_api_url, normalize_api_url

    candidate = api_url or os.getenv("JEJAKKBM_API_URL") or load_saved_api_url()
    if not candidate:
        raise RuntimeError(
            "Mode client membutuhkan alamat server. Isi JEJAKKBM_API_URL, "
            "jalankan dengan --server-url, atau simpan alamat melalui layar login."
        )

    normalized = normalize_api_url(candidate)
    os.environ["JEJAKKBM_API_URL"] = normalized
    logging.info("Menyiapkan runtime JejakKBM (client); API=%s", normalized)
    return data_path


def _read_argument(name: str) -> str | None:
    arguments = sys.argv[1:]
    for index, argument in enumerate(arguments):
        if argument == name and index + 1 < len(arguments):
            return arguments[index + 1]
        if argument.startswith(f"{name}="):
            return argument.split("=", 1)[1]
    return None


def _has_argument(name: str) -> bool:
    return name in sys.argv[1:]


def resolve_startup_mode() -> str:
    """Pilih standalone, client, atau server dari argumen dan environment."""
    requested = (os.getenv("JEJAKKBM_MODE") or "").strip().lower()
    if requested not in {"", "standalone", "client", "server"}:
        raise RuntimeError(
            "JEJAKKBM_MODE harus bernilai standalone, client, atau server."
        )

    if requested == "server" or _has_argument("--server"):
        return "server"
    if requested == "client" or _has_argument("--client"):
        return "client"
    if requested == "standalone":
        return "standalone"
    if _read_argument("--server-url") or os.getenv("JEJAKKBM_API_URL"):
        return "client"

    from frontend.api import load_saved_api_url

    if load_saved_api_url():
        return "client"
    return "standalone"


def _add_backend_import_path() -> None:
    """Tambahkan folder backend saat berjalan dari source; build menyertakan modulnya."""
    backend_path = Path(__file__).resolve().parent / "backend"
    if backend_path.is_dir() and str(backend_path) not in sys.path:
        sys.path.insert(0, str(backend_path))


def initialize_database() -> None:
    """Buat tabel awal dan tambahkan kolom auth/cutoff tanpa menghapus data lama."""
    _add_backend_import_path()
    from sqlalchemy import inspect, text

    from app import models  # noqa: F401 - mendaftarkan model ke metadata
    from app.database import Base, engine

    Base.metadata.create_all(bind=engine)
    user_columns = {
        column["name"] for column in inspect(engine).get_columns("users")
    }
    journal_columns = {
        column["name"] for column in inspect(engine).get_columns("daily_journals")
    }
    schedule_slot_columns = {
        column["name"] for column in inspect(engine).get_columns("schedule_slots")
    }
    with engine.begin() as connection:
        if "password_hash" not in user_columns:
            connection.execute(
                text("ALTER TABLE users ADD COLUMN password_hash VARCHAR(255)")
            )
        if "token_version" not in user_columns:
            connection.execute(
                text(
                    "ALTER TABLE users ADD COLUMN "
                    "token_version INTEGER NOT NULL DEFAULT 0"
                )
            )
        if "submitted_at" not in journal_columns:
            connection.execute(
                text("ALTER TABLE daily_journals ADD COLUMN submitted_at DATETIME")
            )
        if "is_late" not in journal_columns:
            connection.execute(
                text(
                    "ALTER TABLE daily_journals ADD COLUMN "
                    "is_late BOOLEAN NOT NULL DEFAULT 0"
                )
            )
        if "is_active" not in schedule_slot_columns:
            connection.execute(
                text(
                    "ALTER TABLE schedule_slots ADD COLUMN "
                    "is_active BOOLEAN NOT NULL DEFAULT 1"
                )
            )
    logging.info("Database siap: %s", engine.url.database)


def start_backend(timeout_seconds: float = 15.0):
    """Jalankan FastAPI di loopback dengan port lokal yang dipilih otomatis."""
    _add_backend_import_path()
    initialize_database()

    import uvicorn
    from app.main import app as api_app

    listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    listener.bind(("127.0.0.1", 0))
    listener.listen(128)
    listener.setblocking(False)
    port = listener.getsockname()[1]
    api_url = f"http://127.0.0.1:{port}"
    os.environ["JEJAKKBM_API_URL"] = api_url

    config = uvicorn.Config(
        api_app,
        host="127.0.0.1",
        port=port,
        log_level="warning",
        access_log=False,
        log_config=None,  # Aplikasi windowed tidak memiliki stdout/stderr console.
    )
    server = uvicorn.Server(config)
    thread = threading.Thread(
        target=server.run,
        kwargs={"sockets": [listener]},
        name="JejakKBM-API",
        daemon=True,
    )
    thread.start()

    deadline = time.monotonic() + timeout_seconds
    last_error: Exception | None = None
    while time.monotonic() < deadline:
        if not thread.is_alive():
            break
        try:
            response = httpx.get(f"{api_url}/health", timeout=0.5)
            if response.status_code == 200:
                logging.info("Backend siap di %s", api_url)
                return server, thread, api_url
        except httpx.RequestError as error:
            last_error = error
        time.sleep(0.15)

    server.should_exit = True
    thread.join(timeout=3)
    message = "Backend lokal JejakKBM gagal menyala."
    if last_error:
        message += f" Detail koneksi terakhir: {last_error}"
    raise RuntimeError(message)


def stop_backend(server, thread: threading.Thread) -> None:
    server.should_exit = True
    thread.join(timeout=3)


def _show_startup_error(message: str) -> None:
    try:
        ctypes.windll.user32.MessageBoxW(
            None,
            message,
            "JejakKBM - Gagal Memulai",
            0x10,
        )
    except (AttributeError, OSError):
        print(message, file=sys.stderr)


def _run_gui() -> None:
    import flet as ft
    from frontend.app import main

    ft.run(
        main,
        name=APP_NAME,
        view=ft.AppView.FLET_APP,
    )


def run_desktop_app() -> None:
    """Entry point Windows: standalone, client server pusat, atau server."""
    try:
        mode = resolve_startup_mode()
        if mode == "server":
            from server_runtime import run_server

            run_server()
            return

        if mode == "client":
            data_path = prepare_client_runtime(_read_argument("--server-url"))
            logging.info("Folder data client: %s", data_path)
            _run_gui()
            return

        data_path = prepare_runtime()
        logging.info("Folder data aplikasi: %s", data_path)
        server, thread, api_url = start_backend()
        logging.info("Membuka GUI desktop; API=%s", api_url)
        try:
            _run_gui()
        finally:
            stop_backend(server, thread)
    except Exception as error:
        details = traceback.format_exc()
        try:
            logging.exception("Startup JejakKBM gagal.")
            log_location = get_user_data_dir() / "launcher.log"
        except Exception:
            log_location = Path("launcher.log")
        _show_startup_error(
            f"JejakKBM tidak dapat dijalankan.\n\n{error}\n\n"
            f"Log lengkap: {log_location}\n\n{details[-1800:]}"
        )
        raise


if __name__ == "__main__":
    run_desktop_app()
