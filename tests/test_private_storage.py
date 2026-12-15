from pathlib import Path

import pytest

from services.private_storage import read_private_file, save_private_file


def test_local_private_storage_round_trip(tmp_path):
    config = {"PRIVATE_UPLOAD_DIR": str(tmp_path / "private")}
    save_private_file("aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa.pdf", b"%PDF-1.7 private", config)
    assert read_private_file("aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa.pdf", config) == b"%PDF-1.7 private"
    assert (tmp_path / "private" / "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa.pdf").is_file()


def test_local_private_storage_does_not_overwrite_existing_key(tmp_path):
    config = {"PRIVATE_UPLOAD_DIR": str(tmp_path / "private")}
    save_private_file("bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb.pdf", b"first", config)
    with pytest.raises(FileExistsError):
        save_private_file("bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb.pdf", b"second", config)
    assert read_private_file("bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb.pdf", config) == b"first"


def test_partial_object_storage_configuration_fails_closed(tmp_path):
    config = {
        "PRIVATE_UPLOAD_DIR": str(tmp_path / "private"),
        "OBJECT_STORAGE_BUCKET": "private-bucket",
        "OBJECT_STORAGE_ACCESS_KEY": "access",
        "OBJECT_STORAGE_SECRET_KEY": "",
    }
    with pytest.raises(RuntimeError, match="tidak lengkap"):
        save_private_file("cccccccccccccccccccccccccccccccccccccccccccccccc.pdf", b"data", config)


def test_private_storage_rejects_path_traversal(tmp_path):
    config = {"PRIVATE_UPLOAD_DIR": str(tmp_path / "private")}
    with pytest.raises(ValueError, match="tidak valid"):
        save_private_file("../outside.pdf", b"nope", config)
    with pytest.raises(ValueError, match="tidak valid"):
        read_private_file("../../secret", config)


def test_local_private_storage_rejects_symlinked_directory(tmp_path):
    outside = tmp_path / "outside"
    outside.mkdir()
    private = tmp_path / "private-link"
    try:
        private.symlink_to(outside, target_is_directory=True)
    except OSError as exc:
        if getattr(exc, "winerror", None) == 1314:
            pytest.skip("Windows symlink privilege is not enabled.")
        raise
    config = {"PRIVATE_UPLOAD_DIR": str(private)}
    with pytest.raises(RuntimeError, match="tidak aman"):
        save_private_file("dddddddddddddddddddddddddddddddddddddddddddddddd.pdf", b"secret", config)
    assert list(outside.iterdir()) == []


def test_local_private_storage_refuses_symlink_object_on_read_and_delete(tmp_path):
    from services.private_storage import delete_private_file

    outside = tmp_path / "outside.pdf"
    outside.write_bytes(b"not private")
    private = tmp_path / "private"
    private.mkdir()
    key = "eeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeee.pdf"
    try:
        (private / key).symlink_to(outside)
    except OSError as exc:
        if getattr(exc, "winerror", None) == 1314:
            pytest.skip("Windows symlink privilege is not enabled.")
        raise
    config = {"PRIVATE_UPLOAD_DIR": str(private)}
    with pytest.raises(FileNotFoundError):
        read_private_file(key, config)
    with pytest.raises(RuntimeError, match="symbolic link"):
        delete_private_file(key, config)
    assert outside.read_bytes() == b"not private"


def test_s3_private_storage_closes_streaming_body_after_read(monkeypatch):
    import sys
    from io import BytesIO
    from types import SimpleNamespace

    from services.private_storage import read_private_file

    class TrackedBody(BytesIO):
        was_closed = False

        def close(self):
            self.was_closed = True
            super().close()

    body = TrackedBody(b"private object")
    fake_client = SimpleNamespace(
        get_object=lambda **kwargs: {"Body": body}
    )
    monkeypatch.setitem(
        sys.modules, "boto3",
        SimpleNamespace(client=lambda *args, **kwargs: fake_client),
    )
    config = {
        "OBJECT_STORAGE_BUCKET": "private-bucket",
        "OBJECT_STORAGE_ACCESS_KEY": "access",
        "OBJECT_STORAGE_SECRET_KEY": "secret",
    }

    assert read_private_file(
        "ffffffffffffffffffffffffffffffffffffffffffffffff.pdf", config
    ) == b"private object"
    assert body.was_closed
