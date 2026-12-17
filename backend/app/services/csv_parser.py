import re

import pandas as pd

from app.services.dates import date_order, parse_date

# Bank statements (CSV and PDF) live in statement_parser.py.
INVOICE_COLUMN_ALIASES = {
    "invoice_number": ["invoice_number", "invoice_no", "invoice_id", "number"],
    "invoice_date": ["invoice_date", "date", "issue_date"],
    "amount": ["amount", "total", "total_amount", "value"],
    "customer_name": ["customer_name", "customer", "client", "client_name"],
}

REQUIRED_INVOICE_FIELDS = ["invoice_number", "invoice_date", "amount"]


def _normalize_column(name: str) -> str:
    name = name.strip().lower()
    return re.sub(r"[\s\-]+", "_", name)


def _resolve_columns(columns: list[str], aliases: dict[str, list[str]]) -> dict[str, str]:
    """Map our canonical field name -> actual column name in the dataframe."""
    resolved: dict[str, str] = {}
    for field, candidates in aliases.items():
        for candidate in candidates:
            if candidate in columns:
                resolved[field] = candidate
                break
    return resolved


def _load(file_path: str, aliases: dict[str, list[str]], required: list[str]) -> tuple[pd.DataFrame, dict[str, str]]:
    # dtype=str keeps dates as written ("03/08/2026"), so date_order sees the raw text.
    df = pd.read_csv(file_path, dtype=str, keep_default_na=False)
    df.columns = [_normalize_column(c) for c in df.columns]

    field_map = _resolve_columns(list(df.columns), aliases)
    missing = [f for f in required if f not in field_map]
    if missing:
        raise ValueError(
            f"CSV is missing required column(s): {missing}. Found columns: {list(df.columns)}"
        )
    return df, field_map


def parse_invoices_csv(file_path: str) -> tuple[list[dict], list[str]]:
    """Returns (rows, errors). Each row: {invoice_number, invoice_date, amount, customer_name}."""
    df, field_map = _load(file_path, INVOICE_COLUMN_ALIASES, REQUIRED_INVOICE_FIELDS)
    order = date_order(df[field_map["invoice_date"]].tolist())

    rows: list[dict] = []
    errors: list[str] = []
    for i, raw in df.iterrows():
        try:
            customer = raw[field_map["customer_name"]].strip() if "customer_name" in field_map else ""
            rows.append(
                {
                    "invoice_number": raw[field_map["invoice_number"]].strip(),
                    "invoice_date": parse_date(raw[field_map["invoice_date"]], order),
                    "amount": float(raw[field_map["amount"]].replace(",", "")),
                    "customer_name": customer or None,
                }
            )
        except Exception as exc:
            errors.append(f"row {i + 2}: {exc}")

    return rows, errors
