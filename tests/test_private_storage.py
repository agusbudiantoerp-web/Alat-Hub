import os

import pytest

from private_storage import delete_private_object, get_private_object, put_private_object


FILENAME = "a" * 32 + ".pdf"


def test_local_private_storage_round_trip_and_delete(tmp_path, monkeypatch):
    monkeypatch.setenv("PRIVATE_STORAGE_BACKEND", "local")
    payload = b"%PDF-1.7\nprivate-evidence"
    put_private_object(FILENAME, payload, "application/pdf", root=str(tmp_path))
    target = tmp_path / "private" / "order-evidence" / FILENAME
    assert target.exists()
    assert get_private_object(FILENAME, root=str(tmp_path)) == payload
    delete_private_object(FILENAME, root=str(tmp_path))
    with pytest.raises(FileNotFoundError):
        get_private_object(FILENAME, root=str(tmp_path))


@pytest.mark.parametrize("filename", ["../escape.pdf", "not-a-uuid.pdf", "a" * 32 + ".exe"])
def test_private_storage_rejects_unsafe_keys(tmp_path, monkeypatch, filename):
    monkeypatch.setenv("PRIVATE_STORAGE_BACKEND", "local")
    with pytest.raises(ValueError):
        put_private_object(filename, b"payload", "application/pdf", root=str(tmp_path))


def test_private_storage_rejects_unsupported_mime(tmp_path, monkeypatch):
    monkeypatch.setenv("PRIVATE_STORAGE_BACKEND", "local")
    with pytest.raises(ValueError):
        put_private_object(FILENAME, b"payload", "text/html", root=str(tmp_path))


def test_s3_backend_requires_bucket(tmp_path, monkeypatch):
    monkeypatch.setenv("PRIVATE_STORAGE_BACKEND", "s3")
    monkeypatch.delenv("PRIVATE_STORAGE_BUCKET", raising=False)
    with pytest.raises(RuntimeError, match="PRIVATE_STORAGE_BUCKET"):
        put_private_object(FILENAME, b"%PDF-", "application/pdf", root=str(tmp_path))

def test_company_documents_use_separate_private_namespace(tmp_path, monkeypatch):
    monkeypatch.setenv("PRIVATE_STORAGE_BACKEND", "local")
    payload = b"%PDF-1.7\\nprivate-company-document"
    put_private_object(FILENAME, payload, "application/pdf", root=str(tmp_path), namespace="company-documents")
    company_path = tmp_path / "private" / "company-documents" / FILENAME
    order_path = tmp_path / "private" / "order-evidence" / FILENAME
    assert company_path.exists()
    assert not order_path.exists()
    assert get_private_object(FILENAME, root=str(tmp_path), namespace="company-documents") == payload
    with pytest.raises(FileNotFoundError):
        get_private_object(FILENAME, root=str(tmp_path), namespace="order-evidence")
    delete_private_object(FILENAME, root=str(tmp_path), namespace="company-documents")
