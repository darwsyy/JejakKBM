"""Penghubung sederhana antara GUI Flet dan backend FastAPI."""

import os
from urllib.parse import urlsplit

import httpx


DEFAULT_API_URL = "http://127.0.0.1:8000"


def normalize_api_url(value: str | None = None) -> str:
    """Ambil dan validasi alamat dasar API tanpa mengunci konfigurasi saat import."""
    candidate = (value or os.getenv("JEJAKKBM_API_URL") or DEFAULT_API_URL).strip()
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
