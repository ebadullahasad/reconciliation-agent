import datetime

from sqlalchemy import Date, DateTime, Float, ForeignKey, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


class Transaction(Base):
    """A single row from an uploaded bank statement."""

    __tablename__ = "transactions"

    id: Mapped[int] = mapped_column(primary_key=True)
    date: Mapped[datetime.date] = mapped_column(Date)
    description: Mapped[str] = mapped_column(String, default="")
    amount: Mapped[float] = mapped_column(Float)
    reference: Mapped[str | None] = mapped_column(String, nullable=True)
    created_at: Mapped[datetime.datetime] = mapped_column(
        DateTime, default=datetime.datetime.utcnow
    )

    reconciliation_results: Mapped[list["ReconciliationResult"]] = relationship(
        back_populates="transaction"
    )


class Invoice(Base):
    """A single invoice, uploaded via CSV (Phase 1) or parsed from a PDF (Phase 2)."""

    __tablename__ = "invoices"

    id: Mapped[int] = mapped_column(primary_key=True)
    invoice_number: Mapped[str] = mapped_column(String, unique=True, index=True)
    invoice_date: Mapped[datetime.date] = mapped_column(Date)
    amount: Mapped[float] = mapped_column(Float)
    customer_name: Mapped[str | None] = mapped_column(String, nullable=True)
    source: Mapped[str] = mapped_column(String, default="csv")  # "csv" | "pdf"
    created_at: Mapped[datetime.datetime] = mapped_column(
        DateTime, default=datetime.datetime.utcnow
    )

    reconciliation_result: Mapped["ReconciliationResult | None"] = relationship(
        back_populates="invoice", uselist=False
    )


# Internal names, for the worker, logs and debugging. Users never see these:
# the batch status API maps them to plain words.
UPLOAD_STATUSES = ("pending", "queued", "validating", "parsing", "processed", "failed")
TERMINAL_UPLOAD_STATUSES = ("processed", "failed")
BATCH_STAGES = ("processing_files", "waiting_for_statement", "matching", "explaining", "ready", "failed")


class Batch(Base):
    """One request-urls call. Holds the pipeline stage that can't be derived
    from the file rows (matching, explaining, ready), and is the row the worker
    atomically claims so the next stage starts exactly once."""

    __tablename__ = "batches"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    category: Mapped[str] = mapped_column(String)  # "invoice" | "statement"
    stage: Mapped[str] = mapped_column(String, default="processing_files")  # see BATCH_STAGES
    error: Mapped[str | None] = mapped_column(Text, nullable=True)  # user-facing reason
    created_at: Mapped[datetime.datetime] = mapped_column(
        DateTime, default=datetime.datetime.utcnow
    )
    updated_at: Mapped[datetime.datetime] = mapped_column(
        DateTime, default=datetime.datetime.utcnow, onupdate=datetime.datetime.utcnow
    )

    uploads: Mapped[list["Upload"]] = relationship(back_populates="batch")


class Upload(Base):
    """One file in an upload batch. The API creates it as "pending" when it
    hands out the presigned slip, the worker moves it through the statuses, and
    the frontend polls it by batch_id."""

    __tablename__ = "uploads"

    id: Mapped[int] = mapped_column(primary_key=True)
    batch_id: Mapped[str] = mapped_column(ForeignKey("batches.id"), index=True)
    object_key: Mapped[str] = mapped_column(String, unique=True)
    category: Mapped[str] = mapped_column(String)  # "invoice" | "statement"
    filename: Mapped[str] = mapped_column(String)
    status: Mapped[str] = mapped_column(String, default="pending")  # see UPLOAD_STATUSES
    error: Mapped[str | None] = mapped_column(Text, nullable=True)  # user-facing reason or note
    error_detail: Mapped[str | None] = mapped_column(Text, nullable=True)  # technical, for us
    rows_inserted: Mapped[int | None] = mapped_column(nullable=True)
    created_at: Mapped[datetime.datetime] = mapped_column(
        DateTime, default=datetime.datetime.utcnow
    )
    updated_at: Mapped[datetime.datetime] = mapped_column(
        DateTime, default=datetime.datetime.utcnow, onupdate=datetime.datetime.utcnow
    )

    batch: Mapped["Batch"] = relationship(back_populates="uploads")


class ReconciliationResult(Base):
    """Outcome of matching one invoice against the transaction pool, plus the
    human-approval state for anything the matcher couldn't confirm on its own."""

    __tablename__ = "reconciliation_results"
    __table_args__ = (UniqueConstraint("invoice_id", name="uq_reconciliation_invoice"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    invoice_id: Mapped[int] = mapped_column(ForeignKey("invoices.id"))
    transaction_id: Mapped[int | None] = mapped_column(
        ForeignKey("transactions.id"), nullable=True
    )

    status: Mapped[str] = mapped_column(String)  # "matched" | "needs_review"

    # Populated by the explainer node, only for "needs_review" rows.
    possible_reasons: Mapped[str | None] = mapped_column(Text, nullable=True)  # JSON list
    confidence: Mapped[str | None] = mapped_column(String, nullable=True)  # high|medium|low

    # Human-in-the-loop approval, set from the dashboard.
    review_status: Mapped[str] = mapped_column(String, default="pending")  # pending|approved|rejected

    created_at: Mapped[datetime.datetime] = mapped_column(
        DateTime, default=datetime.datetime.utcnow
    )
    updated_at: Mapped[datetime.datetime] = mapped_column(
        DateTime, default=datetime.datetime.utcnow, onupdate=datetime.datetime.utcnow
    )

    invoice: Mapped["Invoice"] = relationship(back_populates="reconciliation_result")
    transaction: Mapped["Transaction | None"] = relationship(
        back_populates="reconciliation_results"
    )
