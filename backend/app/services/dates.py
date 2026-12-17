import re
from datetime import date

from dateutil import parser as date_parser

_NUMERIC_DATE = re.compile(r"^\s*(\d{1,4})[/\-.](\d{1,2})[/\-.](\d{1,4})")
_YEAR_FIRST = re.compile(r"^\s*\d{4}[/\-.]")


def date_order(values: list[str]) -> str:
    """Decide once, from a whole column, whether numeric dates are day-first
    ("dmy") or month-first ("mdy"). Deciding per value would misread
    "03/08/2026" (3 Aug) as 8 March. A part above 12 proves where the day is;
    year-first values (2026-08-03) are unambiguous on their own and don't vote;
    if nothing proves it, assume day-first, as Pakistani banks write dates."""
    for value in values:
        match = _NUMERIC_DATE.match(str(value))
        if not match or len(match.group(1)) == 4:
            continue
        first, second = int(match.group(1)), int(match.group(2))
        if first > 12:
            return "dmy"
        if second > 12:
            return "mdy"
    return "dmy"


def parse_date(value: str, order: str, fuzzy: bool = False) -> date:
    text = str(value)
    if _YEAR_FIRST.match(text):
        return date_parser.parse(text, yearfirst=True, dayfirst=False, fuzzy=fuzzy).date()
    return date_parser.parse(text, dayfirst=order == "dmy", fuzzy=fuzzy).date()
