"""The movement every parser produces, and small text helpers."""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal

_MONTHS = {
    "ENE": 1, "FEB": 2, "MAR": 3, "ABR": 4, "MAY": 5, "JUN": 6, "JUL": 7,
    "AGO": 8, "SEP": 9, "SET": 9, "OCT": 10, "NOV": 11, "DIC": 12,
}  # fmt: skip
MONTH = "(?:" + "|".join(_MONTHS) + ")"
AMOUNT = r"\d[\d,]*\.\d{2}"


class ParseError(ValueError):
    """An email or statement that looks right but cannot be read safely.

    Messages must stay free of amounts, merchants and account numbers: they
    end up in the cluster logs.
    """


def month_number(abbreviation: str) -> int:
    return _MONTHS[abbreviation.upper()[:3]]


def money(text: str) -> Decimal:
    """'1,234.50' -> 1234.50; the bank writes negatives with a trailing minus."""
    text = text.strip()
    value = Decimal(text.rstrip("-").replace(",", ""))
    return -value if text.endswith("-") else value


def norm(text: str) -> str:
    """Upper-case alphanumerics without accents, for comparing names."""
    plain = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    return re.sub(r"[^A-Z0-9]", "", plain.upper())


def same_name(a: str, b: str) -> bool:
    """Statements cut merchant names short and notices add terminal codes."""
    a, b = norm(a), norm(b)
    if a == b:
        return bool(a)
    return min(len(a), len(b)) >= 6 and (a.startswith(b) or b.startswith(a))


@dataclass(frozen=True)
class Movement:
    ending: str
    """Last four digits of the account or card."""
    currency: str
    day: date
    description: str
    debit: Decimal = Decimal(0)
    credit: Decimal = Decimal(0)
    reference: str = ""
    balance: Decimal = Decimal(0)
    interest: bool = False
    # Only for movements read from a notice:
    kind: str = ""
    """purchase | payment | transfer | sinpe_movil | sinpe"""
    at: datetime | None = None
    message_id: str = ""
