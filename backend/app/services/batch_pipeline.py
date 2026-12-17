"""Batch-level pipeline: what happens once every file in a batch is final.

Fan-out / fan-in: each file is processed on its own (fan-out). advance_batch is
called whenever a file reaches a final status, and the call that sees the last
file finish claims the batch with an atomic UPDATE (fan-in), so matching starts
exactly once even if several workers finish files at the same moment."""

import datetime
import logging
from contextlib import contextmanager

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.database import SessionLocal, engine
from app.models import TERMINAL_UPLOAD_STATUSES, Batch, Transaction, Upload
from app.services.explainer import run_explainer
from app.services.matcher import run_matcher

log = logging.getLogger("batch_pipeline")

STALE_PENDING_MINUTES = 10  # upload slips expire after 5 minutes
MATCHING_LOCK_KEY = 91337  # any fixed number, shared by everything that runs matching

NO_FILES_MESSAGE = "None of the files could be processed. See each file for the reason."
MATCHING_FAILED_MESSAGE = "Matching could not be completed. Please try again."
UPLOAD_EXPIRED_MESSAGE = "The upload did not finish. Please upload the file again."


def _claim(db: Session, batch_id: str, from_stage: str, to_stage: str, error: str | None = None) -> bool:
    """Move a batch to the next stage only if it is still in from_stage. When two
    callers race, exactly one UPDATE matches the row; the other gets False."""
    updated = (
        db.query(Batch)
        .filter(Batch.id == batch_id, Batch.stage == from_stage)
        .update({"stage": to_stage, "error": error}, synchronize_session=False)
    )
    db.commit()
    return updated == 1


def _set_stage(db: Session, batch_ids: list[str], stage: str, error: str | None = None) -> None:
    db.query(Batch).filter(Batch.id.in_(batch_ids)).update(
        {"stage": stage, "error": error}, synchronize_session=False
    )
    db.commit()


@contextmanager
def matching_lock():
    """Matching reads and writes every open invoice, so two runs at once (two
    workers, two batches) would fight over the same rows. A Postgres advisory
    lock, held on its own connection, lets one run at a time across processes."""
    with engine.connect() as conn:
        conn.execute(select(func.pg_advisory_lock(MATCHING_LOCK_KEY)))
        try:
            yield
        finally:
            conn.execute(select(func.pg_advisory_unlock(MATCHING_LOCK_KEY)))


def _run_matching(batch_ids: list[str]) -> None:
    try:
        with matching_lock(), SessionLocal() as db:
            run_matcher(db)
            _set_stage(db, batch_ids, "explaining")
            run_explainer(db)  # degrades on its own if the LLM is down, never raises for that
            _set_stage(db, batch_ids, "ready")
    except Exception:
        log.exception("matching failed for batches %s", batch_ids)
        with SessionLocal() as db:
            _set_stage(db, batch_ids, "failed", MATCHING_FAILED_MESSAGE)


def _wake_waiting_batches() -> None:
    """Invoice batches that finished before any statement existed."""
    with SessionLocal() as db:
        waiting = [b_id for (b_id,) in db.query(Batch.id).filter(Batch.stage == "waiting_for_statement")]
        claimed = [b_id for b_id in waiting if _claim(db, b_id, "waiting_for_statement", "matching")]
    if claimed:
        _run_matching(claimed)


def advance_batch(batch_id: str) -> None:
    """Call after any file of the batch reaches "processed" or "failed". Does
    nothing until the last file is final, then starts the next stage once."""
    next_step = None
    with SessionLocal() as db:
        batch = db.get(Batch, batch_id)
        if batch is None or batch.stage != "processing_files":
            return
        statuses = [s for (s,) in db.query(Upload.status).filter(Upload.batch_id == batch_id)]
        if any(s not in TERMINAL_UPLOAD_STATUSES for s in statuses):
            return  # files still in flight; the last one to finish advances the batch

        if "processed" not in statuses:
            _claim(db, batch_id, "processing_files", "failed", NO_FILES_MESSAGE)
        elif batch.category == "statement":
            if _claim(db, batch_id, "processing_files", "ready"):
                next_step = "wake_waiting"
        elif db.query(Transaction.id).first() is None:
            if _claim(db, batch_id, "processing_files", "waiting_for_statement"):
                # A statement may have landed between the check above and this
                # claim, after its own wake-up already ran. Re-check so the
                # batch can't wait forever.
                if db.query(Transaction.id).first() is not None:
                    next_step = "wake_waiting"
        elif _claim(db, batch_id, "processing_files", "matching"):
            next_step = "match"

    if next_step == "match":
        _run_matching([batch_id])
    elif next_step == "wake_waiting":
        _wake_waiting_batches()


def expire_stale_uploads() -> list[str]:
    """Rows still "pending" long after their slip expired never reached S3.
    Mark them failed and return their batch ids so the batches can advance.
    Only call this when the queue is empty: if the worker was down, real
    uploads also sit in "pending" until their queued messages are handled."""
    cutoff = datetime.datetime.utcnow() - datetime.timedelta(minutes=STALE_PENDING_MINUTES)
    with SessionLocal() as db:
        stale = db.query(Upload).filter(Upload.status == "pending", Upload.created_at < cutoff).all()
        batch_ids = sorted({u.batch_id for u in stale})
        for upload in stale:
            upload.status = "failed"
            upload.error = UPLOAD_EXPIRED_MESSAGE
            upload.error_detail = f"still pending {STALE_PENDING_MINUTES} minutes after its slip was issued"
        db.commit()
    return batch_ids
