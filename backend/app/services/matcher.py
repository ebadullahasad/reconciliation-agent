from sqlalchemy.orm import Session

from app.models import Invoice, ReconciliationResult, Transaction

DATE_TOLERANCE_DAYS = 1


def _exact_candidates(
    invoice: Invoice, transactions: list[Transaction], excluded_ids: set[int]
) -> list[Transaction]:
    return [
        t
        for t in transactions
        if t.id not in excluded_ids
        and t.amount == invoice.amount
        and abs((t.date - invoice.invoice_date).days) <= DATE_TOLERANCE_DAYS
    ]


def _closest_candidate(invoice: Invoice, transactions: list[Transaction]) -> Transaction | None:
    if not transactions:
        return None
    return min(
        transactions,
        key=lambda t: (abs(t.amount - invoice.amount), abs((t.date - invoice.invoice_date).days)),
    )


def _is_open(result: ReconciliationResult | None) -> bool:
    # Open = never matched, or flagged for review with no human decision yet.
    return result is None or (result.status == "needs_review" and result.review_status == "pending")


def run_matcher(db: Session) -> list[ReconciliationResult]:
    """Rule-based matching, no LLM. For each open invoice: exact amount match
    within +/-1 day -> "matched"; otherwise -> "needs_review", paired with the
    closest transaction candidate for the explainer node to reason about later.

    Runs after every batch, so it only touches open invoices: matched results
    and anything a human approved or rejected are left alone, and transactions
    already paired with an approved result can't be claimed again."""

    existing = {r.invoice_id: r for r in db.query(ReconciliationResult).all()}
    invoices = [
        i for i in db.query(Invoice).order_by(Invoice.invoice_date).all() if _is_open(existing.get(i.id))
    ]
    transactions = db.query(Transaction).all()
    claimed_transaction_ids: set[int] = {
        r.transaction_id
        for r in existing.values()
        if r.transaction_id is not None and r.review_status == "approved"
    }

    results: list[ReconciliationResult] = []
    for invoice in invoices:
        candidates = _exact_candidates(invoice, transactions, claimed_transaction_ids)

        if candidates:
            best = min(candidates, key=lambda t: abs((t.date - invoice.invoice_date).days))
            status = "matched"
            transaction_id = best.id
            claimed_transaction_ids.add(best.id)
        else:
            closest = _closest_candidate(invoice, transactions)
            status = "needs_review"
            transaction_id = closest.id if closest else None

        result = existing.get(invoice.id)
        if result is None:
            result = ReconciliationResult(invoice_id=invoice.id)
            db.add(result)

        if status == "matched" or result.transaction_id != transaction_id:
            # A new pairing makes any earlier explanation stale; the explainer
            # only fills rows whose reasons are empty, so this re-triggers it.
            result.possible_reasons = None
            result.confidence = None

        result.status = status
        result.transaction_id = transaction_id
        result.review_status = "approved" if status == "matched" else "pending"

        results.append(result)

    db.commit()
    for r in results:
        db.refresh(r)
    return results
