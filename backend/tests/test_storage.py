from hashlib import sha256
from unittest.mock import Mock

import httpx
import pytest

from app.storage import STORAGE_URL, Storage, StorageError


def test_file_integrity_and_expiry(monkeypatch):
    store = Storage("test")
    content = b"private file"
    digest = sha256(content).hexdigest()
    path = f"bucket/project/{digest}"
    relative = f"/object/sign/{path}?token=example"
    request = Mock(return_value=httpx.Response(200, json={"signedURL": relative}))
    monkeypatch.setattr(store, "_request", request)
    download = Mock(return_value=httpx.Response(200, content=content))
    monkeypatch.setattr(httpx, "get", download)
    assert store.download(path, digest) == content
    request.assert_called_once_with("POST", "/object/sign/" + path, json={"expiresIn": 60})
    download.assert_called_once_with(STORAGE_URL + relative, trust_env=False, timeout=15)
    for response in (httpx.Response(200, content=b"changed"), httpx.Response(403, content=content)):
        download.return_value = response
        with pytest.raises(StorageError):
            store.download(path, digest)


def test_mismatched_signed_path_is_never_followed(monkeypatch):
    store = Storage("test")
    response = httpx.Response(200, json={"signedURL": "/object/sign/another?token=test"})
    monkeypatch.setattr(store, "_request", Mock(return_value=response))
    with pytest.raises(StorageError):
        store.signed_url("bucket/project/expected")


def test_public_bucket_blocks_setup(monkeypatch):
    store = Storage("test")
    response = httpx.Response(200, json={"public": True})
    monkeypatch.setattr(store, "_request", Mock(return_value=response))
    with pytest.raises(StorageError, match="private bucket"):
        store.initialize()


def test_conflicting_object_cannot_overwrite_original(monkeypatch):
    store = Storage("test")
    request = Mock(side_effect=[httpx.Response(409), httpx.Response(200, content=b"old")])
    monkeypatch.setattr(store, "_request", request)
    with pytest.raises(StorageError):
        store.put("bucket/project/digest", b"new")
    assert [call.args[0] for call in request.call_args_list] == ["POST", "GET"]
