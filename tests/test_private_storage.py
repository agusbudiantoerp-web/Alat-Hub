from pathlib import Path

import pytest

from services.private_storage import read_private_file, save_private_file


def test_local_private_storage_round_trip(tmp_path):
    config = {"PRIVATE_UPLOAD_DIR": str(tmp_path / "private")}
    save_private_file("random-key.pdf", b"%PDF-1.7 private", config)
    assert read_private_file("random-key.pdf", config) == b"%PDF-1.7 private"
    assert (tmp_path / "private" / "random-key.pdf").is_file()


def test_local_private_storage_does_not_overwrite_existing_key(tmp_path):
    config = {"PRIVATE_UPLOAD_DIR": str(tmp_path / "private")}
    save_private_file("fixed-key.pdf", b"first", config)
    with pytest.raises(FileExistsError):
        save_private_file("fixed-key.pdf", b"second", config)
    assert read_private_file("fixed-key.pdf", config) == b"first"


def test_partial_object_storage_configuration_fails_closed(tmp_path):
    config = {
        "PRIVATE_UPLOAD_DIR": str(tmp_path / "private"),
        "OBJECT_STORAGE_BUCKET": "private-bucket",
        "OBJECT_STORAGE_ACCESS_KEY": "access",
        "OBJECT_STORAGE_SECRET_KEY": "",
    }
    with pytest.raises(RuntimeError, match="tidak lengkap"):
        save_private_file("key.pdf", b"data", config)
