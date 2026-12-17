import uuid
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import Batch, Upload
from app.schemas import (
    BatchFileStatus,
    BatchStatusResponse,
    PresignedBatchRequest,
    PresignedBatchResponse,
    PresignedUploadResponse,
)
from app.services.s3_client import build_object_key, generate_upload_post

router = APIRouter(prefix="/upload", tags=["upload"])

UPLOAD_CATEGORY_RULES = {
    "invoice": {
        "prefix": "invoices",
        "allowed_suffixes": {".csv", ".pdf"},
        "allowed_content_types": {"text/csv", "application/csv", "application/pdf"},
    },
    "statement": {
        "prefix": "statements",
        "allowed_suffixes": {".csv", ".pdf"},
        "allowed_content_types": {"text/csv", "application/csv", "application/pdf"},
    },
}


@router.post("/request-urls", response_model=PresignedBatchResponse)
def request_upload_urls(payload: PresignedBatchRequest, db: Session = Depends(get_db)):

    rules = UPLOAD_CATEGORY_RULES[payload.category]

    problems = []
    for spec in payload.files:
        if spec.content_type not in rules["allowed_content_types"]:
            problems.append(
                {"filename": spec.filename, "error": f"unsupported content type '{spec.content_type}'"}
            )
        suffix = Path(spec.filename).suffix.lower()
        if suffix not in rules["allowed_suffixes"]:
            problems.append({"filename": spec.filename, "error": f"unsupported file extension '{suffix}'"})

    if problems:
        raise HTTPException(
            status_code=400,
            detail={"message": f"invalid file(s) for category '{payload.category}'", "files": problems},
        )

    batch_id = uuid.uuid4().hex
    items = []
    uploads = []
    for spec in payload.files:
        object_key = build_object_key(rules["prefix"], spec.filename)
        presigned = generate_upload_post(object_key, spec.content_type)
        items.append(
            PresignedUploadResponse(
                filename=spec.filename,
                object_key=object_key,
                upload_url=presigned["url"],
                upload_fields=presigned["fields"],
            )
        )
        uploads.append(
            Upload(
                batch_id=batch_id,
                object_key=object_key,
                category=payload.category,
                filename=spec.filename,
            )
        )

    db.add(Batch(id=batch_id, category=payload.category))
    db.add_all(uploads)
    db.commit()

    return PresignedBatchResponse(batch_id=batch_id, files=items)


# Internal stage -> what the user sees.
PUBLIC_BATCH_STATUS = {
    "processing_files": "processing",
    "matching": "processing",
    "explaining": "processing",
    "waiting_for_statement": "action_required",
    "ready": "done",
    "failed": "failed",
}


def _batch_message(batch: Batch, failed_files: int) -> str | None:
    if batch.stage == "waiting_for_statement":
        return "Upload a bank statement to start matching."
    if batch.stage == "failed":
        return batch.error
    if batch.stage == "ready":
        message = "Bank statement processed." if batch.category == "statement" else "Matching complete."
        if failed_files:
            message += f" {failed_files} file(s) could not be processed."
        return message
    return None


def _public_file(upload: Upload, batch_stage: str) -> BatchFileStatus:
    if upload.status == "pending":
        status = "uploading"
    elif upload.status == "failed":
        status = "failed"
    elif upload.status == "processed" and batch_stage == "ready":
        status = "done"  # "done" only once the whole batch has its results
    elif upload.status == "processed" and batch_stage == "failed":
        status = "failed"  # the file was fine; the batch message says what went wrong
    else:
        status = "processing"
    return BatchFileStatus(
        filename=upload.filename,
        status=status,
        rows_inserted=upload.rows_inserted if status == "done" else None,
        message=upload.error if status in ("done", "failed") else None,
    )


@router.get("/batches/{batch_id}", response_model=BatchStatusResponse)
def get_batch_status(batch_id: str, db: Session = Depends(get_db)):
    """What the frontend polls. Top-level status from `batches`, per-file
    status from `uploads`, both mapped to user-facing words."""

    batch = db.get(Batch, batch_id)
    if batch is None:
        raise HTTPException(status_code=404, detail=f"batch '{batch_id}' not found")

    rows = db.query(Upload).filter(Upload.batch_id == batch_id).order_by(Upload.id).all()
    files = [_public_file(r, batch.stage) for r in rows]
    failed = sum(1 for f in files if f.status == "failed")  # count what the user sees
    status = PUBLIC_BATCH_STATUS[batch.stage]

    return BatchStatusResponse(
        batch_id=batch.id,
        category=batch.category,
        status=status,
        message=_batch_message(batch, failed),
        finished=status in ("done", "failed"),
        total=len(rows),
        failed=failed,
        files=files,
    )
