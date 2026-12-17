"""Bank statements as CSV or PDF, across bank layouts.

Both formats are first turned into the same thing, a list of rows of text
cells. One shared step then finds the header row, works out which columns hold
the date, description and money, and turns each line into a transaction.

Supported money layouts (the three common bank exports):
  - one signed "Amount" column
  - separate "Debit" / "Credit" columns (also Withdrawal/Deposit, Paid out/in)
  - "Amount" plus a "Dr/Cr" column
Credits (money in) come out positive, debits negative, so incoming payments
match invoice amounts directly."""

import csv
import io
import re

import pdfplumber

from app.services.dates import date_order, parse_date

ALIASES = {
    "date": {"date", "transaction_date", "txn_date", "trans_date", "posting_date", "posted_date",
             "post_date", "value_date", "booking_date"},
    "description": {"description", "narrative", "narration", "details", "transaction_details",
                    "transaction_description", "particulars", "memo", "remarks"},
    "amount": {"amount", "transaction_amount", "value"},
    "debit": {"debit", "debits", "debit_amount", "withdrawal", "withdrawals", "paid_out", "money_out", "dr"},
    "credit": {"credit", "credits", "credit_amount", "deposit", "deposits", "paid_in", "money_in", "cr"},
    "direction": {"dr_cr", "cr_dr", "drcr", "debit_credit", "type", "transaction_type"},
    "reference": {"reference", "ref", "ref_no", "reference_no", "reference_number", "transaction_ref",
                  "cheque_no", "chq_no", "cheque_number", "instrument_no"},
}
CURRENCY_WORDS = {"pkr", "rs", "usd", "eur", "gbp", "aed", "sar", "inr"}
DEBIT_WORDS = {"D", "DR", "DEBIT", "WITHDRAWAL"}
CREDIT_WORDS = {"C", "CR", "CREDIT", "DEPOSIT"}
HEADER_SCAN_ROWS = 30  # bank exports often put account details above the table
CSV_DELIMITERS = [",", ";", "\t", "|"]
LINE_TOLERANCE = 3  # points: words this close vertically sit on the same line
CELL_GAP = 8  # points: a wider gap between two words starts a new cell

MISSING_COLUMNS = "Could not find the date, description and amount columns in this statement."


class StatementParseError(ValueError):
    """The whole statement is unusable. `user_message` is safe to show users."""

    def __init__(self, user_message: str, detail: str):
        super().__init__(detail)
        self.user_message = user_message


def _canonical(cell) -> str:
    # "Withdrawal (PKR)" -> "withdrawal", "Dr/Cr" -> "dr_cr", "Cheque No." -> "cheque_no"
    words = re.sub(r"[^a-z0-9]+", " ", str(cell or "").lower()).split()
    return "_".join(w for w in words if w not in CURRENCY_WORDS)


def _map_columns(cells: list[str]) -> dict[str, int] | None:
    found: dict[str, int] = {}
    for index, cell in enumerate(cells):
        name = _canonical(cell)
        for field, names in ALIASES.items():
            if name in names and field not in found:
                found[field] = index
    has_money = "amount" in found or ("debit" in found and "credit" in found)
    if "date" in found and "description" in found and has_money:
        return found
    return None


def _cell(row: list[str], index: int) -> str:
    return (row[index] or "").replace("\n", " ").strip() if index < len(row) else ""


def _to_amount(raw: str) -> float | None:
    text = raw.strip().upper()
    if not text or text in {"-", "--", "NIL"}:
        return None
    cleaned = re.sub(r"[^0-9.\-]", "", text)
    if cleaned in {"", "-", ".", "-."}:
        raise ValueError(f"not an amount: {raw!r}")
    value = float(cleaned)
    if text.endswith("DR") or (text.startswith("(") and text.endswith(")")):
        return -abs(value)
    if text.endswith("CR"):
        return abs(value)
    return value


def _signed_amount(row: list[str], columns: dict[str, int]) -> float | None:
    """None means no money moved on this line (opening/closing balance lines)."""
    if "debit" in columns and "credit" in columns:
        debit = _to_amount(_cell(row, columns["debit"])) or 0.0
        credit = _to_amount(_cell(row, columns["credit"])) or 0.0
        if debit == 0 and credit == 0:
            return None
        return abs(credit) - abs(debit)

    amount = _to_amount(_cell(row, columns["amount"]))
    if amount is None:
        return None
    if "direction" in columns:
        word = _cell(row, columns["direction"]).upper()
        if word in DEBIT_WORDS:
            return -abs(amount)
        if word in CREDIT_WORDS:
            return abs(amount)
    return amount


def _find_header(rows: list[list[str]]) -> tuple[int, dict[str, int]]:
    for index, row in enumerate(rows[:HEADER_SCAN_ROWS]):
        columns = _map_columns(row)
        if columns:
            return index, columns
    raise StatementParseError(
        MISSING_COLUMNS, f"no row with date, description and amount columns in the first {HEADER_SCAN_ROWS} rows"
    )


def _transactions(rows: list[list[str]]) -> tuple[list[dict], list[str]]:
    header_index, columns = _find_header(rows)
    header_key = [_canonical(c) for c in rows[header_index]]
    body = list(enumerate(rows[header_index + 1:], start=header_index + 2))
    order = date_order([_cell(row, columns["date"]) for _, row in body])

    transactions: list[dict] = []
    errors: list[str] = []
    for line_number, row in body:
        if not any(_cell(row, i) for i in range(len(row))):
            continue  # blank line
        if [_canonical(c) for c in row] == header_key:
            continue  # header repeated at the top of the next PDF page
        date_text = _cell(row, columns["date"])
        if not date_text:
            continue  # totals, opening balance, wrapped description lines
        try:
            amount = _signed_amount(row, columns)
            if amount is None:
                continue
            transactions.append(
                {
                    "date": parse_date(date_text, order),
                    "description": _cell(row, columns["description"]),
                    "amount": amount,
                    "reference": (_cell(row, columns["reference"]) or None) if "reference" in columns else None,
                }
            )
        except Exception as exc:
            errors.append(f"row {line_number}: {exc}")
    return transactions, errors


def parse_statement_csv(file_path: str) -> tuple[list[dict], list[str]]:
    """Returns (rows, errors). Each row: {date, description, amount, reference}."""
    with open(file_path, encoding="utf-8-sig", newline="") as f:
        text = f.read()
    # Try each common delimiter and keep the first one that reveals a header;
    # more reliable than guessing from a preamble full of commas and colons.
    for delimiter in CSV_DELIMITERS:
        rows = list(csv.reader(io.StringIO(text), delimiter=delimiter))
        try:
            return _transactions(rows)
        except StatementParseError:
            continue
    raise StatementParseError(MISSING_COLUMNS, f"no header found with delimiters {CSV_DELIMITERS}")


def _ruled_rows(pages) -> list[list[str]]:
    """Tables drawn with lines: pdfplumber finds the cells from the lines."""
    rows: list[list[str]] = []
    for page in pages:
        for table in page.extract_tables():
            rows.extend([[cell or "" for cell in row] for row in table])
    return rows


def _lines_of_cells(pages) -> list[list[dict]]:
    """Every text line as cells: words grouped into lines by height, and words
    close together merged into one cell ("Transfer Ali" stays one cell)."""
    lines: list[list[dict]] = []
    for page in pages:
        words = sorted(page.extract_words(), key=lambda w: (w["top"], w["x0"]))
        current: list[dict] = []
        for word in words:
            if current and abs(word["top"] - current[0]["top"]) > LINE_TOLERANCE:
                lines.append(current)
                current = []
            current.append(word)
        if current:
            lines.append(current)

    result = []
    for line in lines:
        cells: list[dict] = []
        for word in sorted(line, key=lambda w: w["x0"]):
            if cells and word["x0"] - cells[-1]["x1"] <= CELL_GAP:
                cells[-1]["text"] += " " + word["text"]
                cells[-1]["x1"] = word["x1"]
            else:
                cells.append({"text": word["text"], "x0": word["x0"], "x1": word["x1"]})
        result.append(cells)
    return result


def _rows_under_header(pages) -> list[list[str]]:
    """Tables without lines: use the header words' positions as the column
    edges, and put every cell under the header it sits beneath. Unlike guessing
    columns from the data, this works when Debit/Credit are mostly empty.
    A cell is matched by its right edge, so right-aligned amounts that start a
    little left of their header still land in the right column."""
    lines = _lines_of_cells(pages)
    for index, line in enumerate(lines):
        if not _map_columns([cell["text"] for cell in line]):
            continue
        anchors = [cell["x0"] for cell in line]
        rows = []
        for cells in lines[index:]:
            row = [""] * len(anchors)
            for cell in cells:
                column = max((i for i, x0 in enumerate(anchors) if x0 <= cell["x1"] - 1), default=0)
                row[column] = (row[column] + " " + cell["text"]).strip()
            rows.append(row)
        return rows
    return []


def parse_statement_pdf(file_path: str) -> tuple[list[dict], list[str]]:
    """Returns (rows, errors) from the transaction table of a text PDF.
    Tries tables drawn with lines first, then columns lined up under the header."""
    with pdfplumber.open(file_path) as pdf:
        pages = list(pdf.pages)
        if not any((page.extract_text() or "").strip() for page in pages):
            raise StatementParseError(
                "This PDF has no readable text. It may be a scanned image.", "no text layer on any page"
            )
        for read_rows in (_ruled_rows, _rows_under_header):
            try:
                return _transactions(read_rows(pages))
            except StatementParseError:
                continue
    raise StatementParseError(
        "No transaction table was found in this PDF.",
        "no table with date, description and amount columns (tried ruled tables and header-aligned columns)",
    )
