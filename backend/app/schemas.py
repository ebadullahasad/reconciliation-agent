import datetime
import re
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

SAFE_FILENAME_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,99}")
MAX_FILES_PER_BATCH = 20


class TransactionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    date: datetime.date
    description: str
    amount: float
    reference: str | None = None


class InvoiceOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    invoice_number: str
    invoice_date: datetime.date
    amount: float
    customer_name: str | None = None
    source: str


class ReconciliationResultOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    status: str
    review_status: str
    confidence: str | None = None
    possible_reasons: str | None = None
    invoice: InvoiceOut
    transaction: TransactionOut | None = None


class FileSpec(BaseModel):
    filename: str
    content_type: str

    @field_validator("filename")
    @classmethod
    def filename_must_be_safe(cls, value: str) -> str:
        if not SAFE_FILENAME_RE.fullmatch(value):
            raise ValueError(
                "filename may only contain letters, digits, '_', '-' and '.', "
                "must start with a letter or digit, and be at most 100 characters "
                "(no spaces, slashes or special characters)"
            )
        return value


class PresignedBatchRequest(BaseModel):
    category: Literal["invoice", "statement"]
    files: list[FileSpec] = Field(min_length=1, max_length=MAX_FILES_PER_BATCH)


class PresignedUploadResponse(BaseModel):
    filename: str
    object_key: str
    upload_url: str
    upload_fields: dict[str, str]


class PresignedBatchResponse(BaseModel):
    batch_id: str
    files: list[PresignedUploadResponse]


# What users see. Internal pipeline names (validating, parsing, matching, ...)
# never leave the backend, so new internal steps don't change this contract.
class BatchFileStatus(BaseModel):
    filename: str
    status: Literal["uploading", "processing", "done", "failed"]
    rows_inserted: int | None = None  # only once "done", e.g. "40 transactions added"
    message: str | None = None  # plain-language reason (failed) or note (done)


class BatchStatusResponse(BaseModel):
    batch_id: str
    category: Literal["invoice", "statement"]
    status: Literal["processing", "action_required", "done", "failed"]
    message: str | None = None
    finished: bool  # True on done/failed: the frontend can stop polling
    total: int
    failed: int
    files: list[BatchFileStatus]
