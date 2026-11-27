"""Migrate order evidence and company verification documents to private S3 storage."""
import hashlib
import os
from pathlib import Path

from app import app, db, init_db
from private_storage import get_private_object, put_private_object

MIME_BY_EXTENSION = {
    ".pdf": "application/pdf", ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg", ".png": "image/png",
}
DOCUMENT_SETS = (
    ("order_milestone_attachments", "order-evidence"),
    ("company_verification_documents", "company-documents"),
)


def main():
    if os.environ.get("PRIVATE_STORAGE_BACKEND", "").strip().lower() != "s3":
        raise SystemExit("Set PRIVATE_STORAGE_BACKEND=s3 before running this migration.")
    if not os.environ.get("PRIVATE_STORAGE_BUCKET", "").strip():
        raise SystemExit("PRIVATE_STORAGE_BUCKET is required.")
    with app.app_context():
        init_db()
        root = Path(app.config["UPLOAD_FOLDER"]).resolve()
        copied = total = 0
        failures = []
        for table, namespace in DOCUMENT_SETS:
            rows = db().execute(
                f"SELECT id,stored_filename,mime_type FROM {table} ORDER BY id"
            ).fetchall()
            for row in rows:
                total += 1
                filename = row["stored_filename"]
                extension = Path(filename).suffix.lower()
                if extension not in MIME_BY_EXTENSION or MIME_BY_EXTENSION[extension] != row["mime_type"]:
                    failures.append((table, row["id"], "metadata MIME/extension mismatch"))
                    continue
                source = root / "private" / namespace / filename
                try:
                    payload = source.read_bytes()
                    if not payload or len(payload) > 5 * 1024 * 1024:
                        raise ValueError("source file is empty or exceeds 5 MiB")
                    put_private_object(filename, payload, row["mime_type"], root=str(root), namespace=namespace)
                    verified = get_private_object(filename, root=str(root), namespace=namespace)
                    if hashlib.sha256(verified).digest() != hashlib.sha256(payload).digest():
                        raise ValueError("S3 verification checksum mismatch")
                    copied += 1
                    print(f"VERIFIED table={table} id={row['id']} bytes={len(payload)}")
                except Exception as exc:
                    failures.append((table, row["id"], str(exc)))
                    print(f"FAILED table={table} id={row['id']}: {exc}")
        print(f"Migration result: {copied}/{total} objects verified; local source files retained.")
        if failures:
            raise SystemExit(f"{len(failures)} object(s) failed. Fix errors and rerun; source files remain intact.")


if __name__ == "__main__":
    main()
