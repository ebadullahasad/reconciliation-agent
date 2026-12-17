import tempfile
from pathlib import Path

from botocore.exceptions import ClientError
from sqlalchemy.orm import Session

from app.models import TERMINAL_UPLOAD_STATUSES, Invoice, Transaction, Upload
from app.services.content_validation import ContentValidationError, validate_content
from app.services.csv_parser import parse_invoices_csv
from app.services.pdf_parser import PDFParseError, parse_invoice_pdf
from app.services.s3_client import delete_object, download_object_bytes
from app.services.statement_parser import StatementParseError, parse_statement_csv, parse_statement_pdf

MAX_ERROR_CHARS = 1000


class PermanentFailure(Exception):
    """The file itself is unusable, so retrying would give the same answer.
    `message` is what the user sees; `detail` is the technical cause, for us."""

    def __init__(self, message: str, detail: str | None = None):
        super().__init__(message)
        self.message = message
        self.detail = detail


def _set_status(db: Session, upload: Upload, status: str) -> None:
    upload.status = status
    db.commit()


def _parse(upload: Upload, suffix: str, content: bytes):
    """Returns (rows, row_errors, invoice_source). Parsing only depends on the
    bytes, so any failure here is permanent, never worth a retry."""
    with tempfile.TemporaryDirectory() as tmp_dir:
        # Keep the real filename so parser error messages name the user's file.
        path = Path(tmp_dir) / upload.filename
        path.write_bytes(content)

        try:
            if upload.category == "statement" and suffix == ".csv":
                rows, errors = parse_statement_csv(str(path))
                return rows, errors, None
            if upload.category == "statement" and suffix == ".pdf":
                rows, errors = parse_statement_pdf(str(path))
                return rows, errors, None
            if upload.category == "invoice" and suffix == ".pdf":
                return [parse_invoice_pdf(str(path))], [], "pdf"
            if upload.category == "invoice" and suffix == ".csv":
                rows, errors = parse_invoices_csv(str(path))
                return rows, errors, "csv"
        except StatementParseError as exc:  # before ValueError: it is a subclass
            raise PermanentFailure(exc.user_message, str(exc))
        except PDFParseError as exc:
            raise PermanentFailure(
                "The invoice number, date or total could not be found in this PDF.", str(exc)
            )
        except ValueError as exc:
            if "missing required column" in str(exc):
                raise PermanentFailure("This file is missing required columns.", str(exc))
            raise PermanentFailure("This file could not be read. It may be damaged.", str(exc))
        except Exception as exc:
            raise PermanentFailure("This file could not be read. It may be damaged.", repr(exc))

    raise PermanentFailure("This file type is not supported here.", f"{upload.category} {suffix}")


def _process(db: Session, upload: Upload) -> None:
    suffix = Path(upload.object_key).suffix.lower()

    _set_status(db, upload, "validating")

    try:
        content = download_object_bytes(upload.object_key)
    except ClientError as exc:
        if exc.response.get("Error", {}).get("Code") in ("NoSuchKey", "404"):
            raise PermanentFailure("The upload did not finish. Please upload the file again.", str(exc))
        raise  # network/permission trouble: transient, let the caller retry

    try:
        validate_content(suffix, content)
    except ContentValidationError as exc:
        delete_object(upload.object_key)  # a file that fails the gate must not linger
        kind = "PDF" if suffix == ".pdf" else "CSV"
        raise PermanentFailure(f"This file is not a valid {kind}.", str(exc))

    _set_status(db, upload, "parsing")
    rows, row_errors, source = _parse(upload, suffix, content)

    duplicates: list[str] = []
    if upload.category == "statement":
        for row in rows:
            db.add(Transaction(**row))
        inserted = len(rows)
    else:
        numbers = [row["invoice_number"] for row in rows]
        existing = {
            n for (n,) in db.query(Invoice.invoice_number).filter(Invoice.invoice_number.in_(numbers))
        }
        inserted = 0
        for row in rows:
            if row["invoice_number"] in existing:
                duplicates.append(row["invoice_number"])
                continue
            db.add(Invoice(**row, source=source))
            existing.add(row["invoice_number"])
            inserted += 1

    detail = "; ".join(row_errors + [f"invoice {n} already exists" for n in duplicates]) or None

    if inserted == 0:
        if duplicates and not row_errors:
            message = (
                "This invoice was already uploaded."
                if len(duplicates) == 1
                else "All invoices in this file were already uploaded."
            )
        elif row_errors:
            message = "None of the rows in this file could be read."
        else:
            message = "No data was found in this file."
        raise PermanentFailure(message, detail)

    notes = []
    if duplicates:
        notes.append(f"{len(duplicates)} already uploaded, skipped")
    if row_errors:
        notes.append(f"{len(row_errors)} row(s) could not be read, skipped")

    # Rows and the "processed" status go in one commit: a crash before this
    # line leaves nothing behind, so a redelivered message starts clean and
    # can't double-insert (statement rows have no other duplicate protection).
    upload.status = "processed"
    upload.rows_inserted = inserted
    upload.error = ("; ".join(notes) + ".") if notes else None
    upload.error_detail = detail[:MAX_ERROR_CHARS] if detail else None
    db.commit()


def process_upload(db: Session, upload: Upload) -> None:
    """Run one uploaded file through validate -> parse -> insert and leave the
    Upload row as "processed" or "failed". Returns normally for both. Raises
    only for transient trouble (S3/DB hiccups), so the caller leaves the SQS
    message for a retry. Safe to call twice: finished rows are skipped."""
    if upload.status in TERMINAL_UPLOAD_STATUSES:
        return

    try:
        _process(db, upload)
    except PermanentFailure as exc:
        db.rollback()
        mark_failed(db, upload, exc.message, exc.detail)


def mark_failed(db: Session, upload: Upload, message: str, detail: str | None = None) -> None:
    upload.status = "failed"
    upload.error = message[:MAX_ERROR_CHARS]
    upload.error_detail = detail[:MAX_ERROR_CHARS] if detail else None
    db.commit()
