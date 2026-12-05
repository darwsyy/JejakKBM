"""Penghubung sederhana antara GUI Flet dan backend FastAPI."""

import json
import os
from pathlib import Path
from urllib.parse import urlsplit

import httpx


DEFAULT_API_URL = "http://127.0.0.1:8000"
CLIENT_CONFIG_FILENAME = "client_config.json"


def get_client_config_path() -> Path:
    """Lokasi konfigurasi client; dapat diarahkan lewat JEJAKKBM_CLIENT_CONFIG."""
    override = os.getenv("JEJAKKBM_CLIENT_CONFIG")
    if override:
        return Path(override).expanduser()
    local_app_data = os.getenv("LOCALAPPDATA")
    base = (
        Path(local_app_data)
        if local_app_data
        else Path.home() / "AppData" / "Local"
    )
    return base / "JejakKBM" / CLIENT_CONFIG_FILENAME


def load_saved_api_url() -> str | None:
    """Baca alamat server yang pernah disimpan dari layar login."""
    try:
        payload = json.loads(
            get_client_config_path().read_text(encoding="utf-8")
        )
    except (OSError, ValueError):
        return None
    value = payload.get("api_url") if isinstance(payload, dict) else None
    if isinstance(value, str) and value.strip():
        return value.strip()
    return None


def normalize_api_url(value: str | None = None) -> str:
    """Ambil dan validasi alamat dasar API tanpa mengunci konfigurasi saat import."""
    candidate = (
        value
        or os.getenv("JEJAKKBM_API_URL")
        or load_saved_api_url()
        or DEFAULT_API_URL
    ).strip()
    parsed = urlsplit(candidate)
    if (
        parsed.scheme not in {"http", "https"}
        or not parsed.hostname
        or parsed.username is not None
        or parsed.password is not None
        or parsed.query
        or parsed.fragment
    ):
        raise ValueError(
            "Alamat API harus berupa URL HTTP/HTTPS yang valid, tanpa kredensial, query, atau fragment."
        )
    return candidate.rstrip("/")


def save_api_url(value: str) -> str:
    """Simpan alamat server agar dipakai lagi pada peluncuran berikutnya."""
    normalized = normalize_api_url(value)
    config_path = get_client_config_path()
    config_path.parent.mkdir(parents=True, exist_ok=True)
    temporary_path = config_path.with_suffix(".tmp")
    temporary_path.write_text(
        json.dumps({"api_url": normalized}, indent=2) + "\n",
        encoding="utf-8",
    )
    temporary_path.replace(config_path)
    return normalized


class ApiClient:
    def __init__(self, base_url: str | None = None):
        self.base_url = normalize_api_url(base_url)
        self.token = None

    def set_base_url(self, base_url: str) -> None:
        """Ganti server API untuk instance client ini saja."""
        self.base_url = normalize_api_url(base_url)

    def request(self, method, path, data=None, params=None):
        headers = {"Authorization": f"Bearer {self.token}"} if self.token else {}
        try:
            response = httpx.request(
                method,
                f"{self.base_url}{path}",
                json=data,
                params=params,
                headers=headers,
                timeout=15,
            )
        except httpx.RequestError as error:
            raise RuntimeError(
                "Tidak dapat terhubung ke backend. Pastikan backend berjalan dan alamat API sesuai konfigurasi aplikasi."
            ) from error

        if response.status_code >= 400:
            try:
                detail = response.json().get("detail", response.text)
            except ValueError:
                detail = response.text
            raise RuntimeError(f"{response.status_code}: {detail}")

        if response.status_code == 204 or not response.content:
            return None
        return response.json()

    def get(self, path, params=None):
        return self.request("GET", path, params=params)

    def download(self, path, params=None):
        headers = {"Authorization": f"Bearer {self.token}"} if self.token else {}
        try:
            response = httpx.get(
                f"{self.base_url}{path}",
                params=params,
                headers=headers,
                timeout=30,
            )
        except httpx.RequestError as error:
            raise RuntimeError(
                "Tidak dapat terhubung ke backend. Pastikan backend berjalan dan alamat API sesuai konfigurasi aplikasi."
            ) from error
        if response.status_code >= 400:
            try:
                detail = response.json().get("detail", response.text)
            except ValueError:
                detail = response.text
            raise RuntimeError(f"{response.status_code}: {detail}")
        return response.content

    def post(self, path, data):
        return self.request("POST", path, data=data)

    def put(self, path, data=None):
        return self.request("PUT", path, data=data)
