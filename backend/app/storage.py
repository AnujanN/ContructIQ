"""Private, local Supabase Storage. Only server code receives the service credential."""

from hashlib import sha256
from urllib.parse import urlsplit

import httpx

from app.config import get_settings

STORAGE_URL = "http://127.0.0.1:54324"
UPLOADS = "constructiq-user-uploads"
SOURCES = "constructiq-source-documents"
LINK_SECONDS = 60


class StorageError(Exception):
    pass


class Storage:
    def __init__(self, service_key: str):
        if not service_key:
            raise StorageError("Run npm run projects:start to configure private storage.")
        self._headers = {"Authorization": f"Bearer {service_key}"}

    def _request(self, method, path, **kwargs):
        try:
            headers = dict(self._headers)
            if "content" in kwargs:
                headers["Content-Type"] = "application/octet-stream"
            return httpx.request(
                method, STORAGE_URL + path, headers=headers, trust_env=False, timeout=15, **kwargs
            )
        except httpx.HTTPError as exc:
            raise StorageError("Local file storage unavailable.") from exc

    def initialize(self):
        for name, size in [(UPLOADS, 2 << 20), (SOURCES, 32 << 20)]:
            path = "/bucket/" + name
            bucket = self._request("GET", path)
            if bucket.status_code in (400, 404):
                self._request(
                    "POST",
                    "/bucket",
                    json={"id": name, "name": name, "public": False, "file_size_limit": size},
                )
                bucket = self._request("GET", path)
            if not bucket.is_success or bucket.json().get("public") is not False:
                raise StorageError(f"Check private bucket {name} (HTTP {bucket.status_code}).")

    def put(self, key: str, data: bytes):
        # Never overwrite. A previous attempt might have uploaded before a DB rollback.
        path = "/object/" + key
        response = self._request("POST", path, content=data)
        if response.is_success:
            return
        if response.status_code in (400, 409):
            previous = self._request("GET", "/object/authenticated/" + key)
            if previous.is_success and sha256(previous.content).digest() == sha256(data).digest():
                return
        raise StorageError("Could not store the original file.")

    def signed_url(self, key: str, seconds: int = LINK_SECONDS) -> str:
        response = self._request("POST", "/object/sign/" + key, json={"expiresIn": seconds})
        if response.is_success:
            url = response.json().get("signedURL", "")
            parts = urlsplit(url)
            if parts.path == "/object/sign/" + key and parts.query:
                return STORAGE_URL + parts.path + "?" + parts.query
        raise StorageError("Could not create a download link.")

    def download(self, key: str, digest: str) -> bytes:
        try:
            response = httpx.get(self.signed_url(key), trust_env=False, timeout=15)
        except httpx.HTTPError as exc:
            raise StorageError("Local file storage unavailable.") from exc
        if not response.is_success or sha256(response.content).hexdigest() != digest:
            raise StorageError("Could not verify the original.")
        return response.content


def local_storage() -> Storage:
    settings = get_settings()
    if settings.app_env not in {"local", "test"}:
        raise StorageError("Local storage is disabled.")
    return Storage(settings.local_storage_service)
