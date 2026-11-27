"""Copy existing local private order evidence into a private S3-compatible bucket.

Run with PRIVATE_STORAGE_BACKEND=s3 and valid bucket credentials. Source files
are retained; every uploaded object is downloaded and SHA-256 verified.
"""
import hashlib
import os
from pathlib import Path

from app import app, db, init_db
from private_storage import get_private_object, put_private_object


MIME_BY_EXTENSION = {
    ".pdf": "application/pdf",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".png": "image/png",
}


def main():
    if os.environ.get("PRIVATE_STORAGE_BACKEND", "").strip().lower() != "s3":
        raise SystemExit("Set PRIVATE_STORAGE_BACKEND=s3 before running this migration.")
    if not os.environ.get("PRIVATE_STORAGE_BUCKET", "").strip():
        raise SystemExit("PRIVATE_STORAGE_BUCKET is required.")
    with app.app_context():
        init_db()
        root = Path(app.config["UPLOAD_FOLDER"]).resolve()
        rows = db().execute(
            "SELECT id,stored_filename,mime_type FROM order_milestone_attachments ORDER BY id"
        ).fetchall()
        copied = 0
        failures = []
        for row in rows:
            filename = row["stored_filename"]
            extension = Path(filename).suffix.lower()
            if extension not in MIME_BY_EXTENSION or MIME_BY_EXTENSION[extension] != row["mime_type"]:
                failures.append((row["id"], "metadata MIME/extension mismatch"))
                continue
            source = root / "private" / "order-evidence" / filename
            try:
                payload = source.read_bytes()
                if not payload or len(payload) > 5 * 1024 * 1024:
                    raise ValueError("source file is empty or exceeds 5 MiB")
                put_private_object(filename, payload, row["mime_type"], root=str(root))
                verified = get_private_object(filename, root=str(root))
                if hashlib.sha256(verified).digest() != hashlib.sha256(payload).digest():
                    raise ValueError("S3 verification checksum mismatch")
                copied += 1
                print(f"VERIFIED attachment_id={row['id']} bytes={len(payload)}")
            except Exception as exc:
                failures.append((row["id"], str(exc)))
                print(f"FAILED attachment_id={row['id']}: {exc}")
        print(f"Migration result: {copied}/{len(rows)} objects verified; local source files retained.")
        if failures:
            raise SystemExit(f"{len(failures)} object(s) failed. Fix errors and rerun; existing bucket keys are overwritten.")


if __name__ == "__main__":
    main()
