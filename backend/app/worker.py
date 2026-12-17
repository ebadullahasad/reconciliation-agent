"""Run with:  cd backend && .venv/bin/python -m app.worker

Pulls S3 "object created" messages off SQS and runs each file through
upload_processor. Separate process from the API, so uploads never wait on it."""

from dotenv import load_dotenv

load_dotenv()

import json
import logging
import signal
import time
from urllib.parse import unquote_plus

from app.database import SessionLocal
from app.models import TERMINAL_UPLOAD_STATUSES, Upload
from app.services.batch_pipeline import advance_batch, expire_stale_uploads
from app.services.sqs_client import delete_message, receive_messages
from app.services.upload_processor import mark_failed, process_upload

log = logging.getLogger("worker")

# Must match "Maximum receives" on the queue's dead-letter setting (3).
MAX_RECEIVES = 3
POLL_BATCH_SIZE = 5
EXPIRE_EVERY_SECONDS = 60
RETRY_FAILED_MESSAGE = "This file could not be processed. Please try again."

_stop = False
_last_expiry = 0.0


def extract_object_keys(body: str) -> list[str]:
    """Object keys from an S3 event message. Returns [] for anything else,
    including the s3:TestEvent S3 sends when the notification is first saved."""
    try:
        event = json.loads(body)
    except json.JSONDecodeError:
        return []
    if not isinstance(event, dict):
        return []

    keys = []
    for record in event.get("Records", []):
        if record.get("eventSource") == "aws:s3" and record.get("eventName", "").startswith("ObjectCreated"):
            # S3 URL-encodes the key in event messages (spaces become "+").
            keys.append(unquote_plus(record["s3"]["object"]["key"]))
    return keys


def mark_queued(keys: list[str]) -> None:
    """Rows still "pending" become "queued" the moment the worker has seen their
    message, so the UI can say "uploaded, waiting in line"."""
    if not keys:
        return
    with SessionLocal() as db:
        db.query(Upload).filter(Upload.object_key.in_(keys), Upload.status == "pending").update(
            {"status": "queued"}, synchronize_session=False
        )
        db.commit()


def fail_after_retries(keys: list[str], attempts: int) -> set[str]:
    batch_ids: set[str] = set()
    try:
        with SessionLocal() as db:
            for upload in db.query(Upload).filter(Upload.object_key.in_(keys)).all():
                if upload.status not in TERMINAL_UPLOAD_STATUSES:
                    mark_failed(db, upload, RETRY_FAILED_MESSAGE, f"processing failed after {attempts} attempts")
                batch_ids.add(upload.batch_id)
    except Exception:
        log.exception("could not mark %s as failed", keys)
    return batch_ids


def _advance(batch_ids: set[str] | list[str]) -> None:
    for batch_id in batch_ids:
        try:
            advance_batch(batch_id)
        except Exception:
            log.exception("could not advance batch %s", batch_id)


def handle_message(message: dict, keys: list[str]) -> None:
    receipt = message["ReceiptHandle"]
    receive_count = int(message.get("Attributes", {}).get("ApproximateReceiveCount", "1"))

    if not keys:
        log.info("ignoring a message with no S3 object-created records (e.g. s3:TestEvent)")
        delete_message(receipt)
        return

    touched: set[str] = set()
    try:
        for key in keys:
            with SessionLocal() as db:
                upload = db.query(Upload).filter(Upload.object_key == key).one_or_none()
                if upload is None:
                    log.warning("no Upload row for %s, skipping", key)
                    continue
                process_upload(db, upload)
                touched.add(upload.batch_id)
                log.info("%s -> %s", key, upload.status)
    except Exception:
        # Transient (S3/DB trouble): don't delete, SQS redelivers after the
        # visibility timeout. On the last allowed attempt, record the failure
        # now; SQS then moves the message to the DLQ for inspection.
        log.exception("processing failed (attempt %d of %d)", receive_count, MAX_RECEIVES)
        if receive_count >= MAX_RECEIVES:
            touched |= fail_after_retries(keys, receive_count)
        _advance(touched)
        return

    # Delete first: matching can take a while (LLM calls), and the file part
    # is already safely recorded, so the message must not be redelivered.
    delete_message(receipt)
    _advance(touched)


def maybe_expire_stale() -> None:
    global _last_expiry
    now = time.monotonic()
    if now - _last_expiry < EXPIRE_EVERY_SECONDS:
        return
    _last_expiry = now
    try:
        _advance(expire_stale_uploads())
    except Exception:
        log.exception("stale upload cleanup failed")


def run() -> None:
    log.info("worker started, waiting for messages")
    while not _stop:
        messages = receive_messages(max_messages=POLL_BATCH_SIZE, wait_seconds=20)
        if not messages:
            # Queue is empty, so a row still "pending" long after its slip
            # expired really never reached S3 (not just waiting in the queue).
            maybe_expire_stale()
            continue
        parsed = [(m, extract_object_keys(m["Body"])) for m in messages]
        mark_queued([key for _, keys in parsed for key in keys])
        for message, keys in parsed:
            handle_message(message, keys)
    log.info("worker stopped")


def _request_stop(signum, frame) -> None:
    global _stop
    _stop = True
    log.info("stop requested, finishing the current batch")


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    signal.signal(signal.SIGINT, _request_stop)
    signal.signal(signal.SIGTERM, _request_stop)
    run()
