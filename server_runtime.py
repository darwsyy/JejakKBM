"""Jalankan satu server JejakKBM untuk dipakai banyak client lewat HTTP."""

from __future__ import annotations

import argparse
import logging
import os
import socket
import sys
from dataclasses import dataclass
from pathlib import Path

from desktop_runtime import (
    get_user_data_dir,
    initialize_database,
    _load_or_create_secret,
)


DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 8000
LOOPBACK_HOSTS = {"127.0.0.1", "localhost", "::1"}


@dataclass(frozen=True)
class ServerSettings:
    data_dir: Path
    database_path: Path
    host: str
    port: int
    allow_lan: bool


def _env_bool(name: str) -> bool:
    return os.getenv(name, "").strip().lower() in {"1", "true", "yes", "on"}


def _server_data_dir(data_dir: str | None = None) -> Path:
    if data_dir:
        return Path(data_dir).expanduser().resolve()
    override = os.getenv("JEJAKKBM_SERVER_DATA_DIR")
    if override:
        return Path(override).expanduser().resolve()
    return (get_user_data_dir() / "server").resolve()


def _database_path(data_dir: Path) -> Path:
    override = os.getenv("JEJAKKBM_DATABASE_PATH")
    if override:
        path = Path(override).expanduser()
        if not path.is_absolute():
            raise RuntimeError(
                "JEJAKKBM_DATABASE_PATH server harus berupa path absolut."
            )
        return path.resolve()
    return data_dir / "jejak_kbm.db"


def _parse_port(value: str | int) -> int:
    try:
        port = int(value)
    except (TypeError, ValueError) as error:
        raise RuntimeError("Port server harus berupa angka.") from error
    if not 1 <= port <= 65535:
        raise RuntimeError("Port server harus berada di antara 1 dan 65535.")
    return port


def _resolve_secret(data_dir: Path) -> str:
    configured = (os.getenv("JEJAKKBM_SECRET_KEY") or "").strip()
    if configured:
        if len(configured) < 32:
            raise RuntimeError(
                "JEJAKKBM_SECRET_KEY server minimal 32 karakter."
            )
        return configured
    return _load_or_create_secret(data_dir / ".secret_key")


def _configure_server_logging(data_dir: Path) -> None:
    handlers: list[logging.Handler] = [
        logging.FileHandler(data_dir / "server.log", encoding="utf-8")
    ]
    if sys.stderr is not None:
        handlers.append(logging.StreamHandler())
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
        handlers=handlers,
        force=True,
    )


def prepare_server_runtime(
    data_dir: str | None = None,
    host: str | None = None,
    port: str | int | None = None,
    allow_lan: bool | None = None,
) -> ServerSettings:
    """Validasi konfigurasi server dan siapkan database serta secret persisten."""
    data_path = _server_data_dir(data_dir)
    resolved_host = (host or os.getenv("JEJAKKBM_HOST") or DEFAULT_HOST).strip()
    if not resolved_host:
        raise RuntimeError("Host server tidak boleh kosong.")
    resolved_port = _parse_port(
        port if port is not None else os.getenv("JEJAKKBM_PORT", DEFAULT_PORT)
    )
    resolved_allow_lan = (
        _env_bool("JEJAKKBM_ALLOW_LAN") if allow_lan is None else allow_lan
    )
    if resolved_host not in LOOPBACK_HOSTS and not resolved_allow_lan:
        raise RuntimeError(
            "Bind non-loopback ditolak. Set JEJAKKBM_ALLOW_LAN=1 atau "
            "tambahkan --allow-lan hanya untuk jaringan tepercaya."
        )

    database_path = _database_path(data_path)
    data_path.mkdir(parents=True, exist_ok=True)
    database_path.parent.mkdir(parents=True, exist_ok=True)
    configured_secret = bool((os.getenv("JEJAKKBM_SECRET_KEY") or "").strip())

    os.environ["JEJAKKBM_DATABASE_PATH"] = str(database_path)
    os.environ["JEJAKKBM_ENV"] = "production"
    os.environ["JEJAKKBM_SECRET_KEY"] = _resolve_secret(data_path)

    _configure_server_logging(data_path)
    logging.info("Menyiapkan server JejakKBM.")
    logging.info("Database server: %s", database_path)
    if configured_secret:
        logging.info("Secret server: dari environment JEJAKKBM_SECRET_KEY")
    else:
        logging.info("Secret server: %s", data_path / ".secret_key")

    return ServerSettings(
        data_dir=data_path,
        database_path=database_path,
        host=resolved_host,
        port=resolved_port,
        allow_lan=resolved_allow_lan,
    )


def _lan_addresses() -> list[str]:
    addresses = set()
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            addresses.add(info[4][0])
    except OSError:
        pass
    return sorted(addresses)


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Server pusat JejakKBM untuk banyak client."
    )
    parser.add_argument("--host", default=None)
    parser.add_argument("--port", default=None)
    parser.add_argument("--data-dir", default=None)
    parser.add_argument("--allow-lan", action="store_true", default=None)
    return parser


def run_server(
    host: str | None = None,
    port: str | int | None = None,
    data_dir: str | None = None,
    allow_lan: bool | None = None,
    argv: list[str] | None = None,
) -> None:
    """Siapkan database lalu jalankan Uvicorn sampai server dihentikan."""
    arguments = list(sys.argv[1:] if argv is None else argv)
    arguments = [
        argument
        for argument in arguments
        if argument not in {"--server", "--client"}
    ]
    parsed, unknown = _build_parser().parse_known_args(arguments)

    settings = prepare_server_runtime(
        data_dir=data_dir if data_dir is not None else parsed.data_dir,
        host=host if host is not None else parsed.host,
        port=port if port is not None else parsed.port,
        allow_lan=allow_lan if allow_lan is not None else parsed.allow_lan,
    )
    if unknown:
        logging.warning("Argumen server diabaikan: %s", " ".join(unknown))
    initialize_database()

    import uvicorn
    from app.main import app as api_app

    if settings.host in LOOPBACK_HOSTS:
        logging.info(
            "Server siap di http://%s:%s", settings.host, settings.port
        )
    else:
        logging.info(
            "Server siap pada port %s; client memakai alamat IPv4 komputer ini.",
            settings.port,
        )
        for address in _lan_addresses():
            logging.info("  http://%s:%s", address, settings.port)

    config = uvicorn.Config(
        api_app,
        host=settings.host,
        port=settings.port,
        log_level="info",
        access_log=True,
        log_config=None,
    )
    server = uvicorn.Server(config)
    try:
        server.run()
    except KeyboardInterrupt:
        logging.info("Server dihentikan.")


def main(argv: list[str] | None = None) -> int:
    try:
        run_server(argv=argv)
    except Exception as error:
        logging.exception("Server JejakKBM gagal dijalankan.")
        if sys.stderr is not None:
            print(f"Server JejakKBM gagal dijalankan: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
