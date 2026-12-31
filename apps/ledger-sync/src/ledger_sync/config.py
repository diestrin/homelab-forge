"""Configuration, sourced entirely from the environment.

This repo is public: everything that describes the bank, the sheet or the
accounts arrives as a Kubernetes Secret projected from Vault (ADR-007).
"""

from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass
from datetime import date, datetime
from zoneinfo import ZoneInfo

TZ = ZoneInfo("America/Costa_Rica")
CURRENCIES = {"USD", "CRC"}
NOTICE_KINDS = {"purchase", "payment", "transfer", "sinpe_movil", "sinpe"}

#: Ending of an account or card (4 digits) -> currency -> name in the sheet.
#: An ending mapped to None is known and deliberately ignored.
AccountMap = dict[str, "dict[str, str] | None"]


def local_today() -> date:
    """Today in Costa Rica, whatever the container's timezone."""
    return datetime.now(TZ).date()


def _require(name: str) -> str:
    value = os.environ.get(name, "").strip()
    if not value:
        raise RuntimeError(f"missing required environment variable: {name}")
    return value


def _int(name: str, default: int) -> int:
    raw = os.environ.get(name, "").strip()
    return int(raw) if raw else default


def parse_account_map(raw: str) -> AccountMap:
    # Error messages never echo the value: it holds account names.
    try:
        data = json.loads(raw)
    except ValueError:
        raise RuntimeError("ACCOUNT_MAP is not valid JSON") from None
    if not isinstance(data, dict) or not data:
        raise RuntimeError("ACCOUNT_MAP must be a non-empty JSON object")
    for ending, names in data.items():
        if not (len(ending) == 4 and ending.isdigit()):
            raise RuntimeError("ACCOUNT_MAP keys must be 4-digit endings")
        if names is None:
            continue
        if not isinstance(names, dict) or not names or not set(names) <= CURRENCIES:
            raise RuntimeError("ACCOUNT_MAP values must be {USD|CRC: name} or null")
    return data


def parse_list(name: str, raw: str) -> tuple[str, ...]:
    try:
        data = json.loads(raw)
    except ValueError:
        data = None
    if not isinstance(data, list) or not data or not all(isinstance(v, str) and v.strip() for v in data):
        raise RuntimeError(f"{name} must be a non-empty JSON list of strings")
    return tuple(v.strip() for v in data)


def parse_senders(name: str, raw: str) -> tuple[str, ...]:
    senders = tuple(v.lower() for v in parse_list(name, raw))
    # They go into a Gmail query, so only plain addresses are allowed.
    if not all(re.fullmatch(r"[\w.+-]+@[\w.-]+", v) for v in senders):
        raise RuntimeError(f"{name} must list plain email addresses")
    return senders


def parse_notice_subjects(raw: str) -> dict[str, str]:
    try:
        data = json.loads(raw)
    except ValueError:
        data = None
    if not isinstance(data, dict) or not data or not set(data) <= NOTICE_KINDS:
        raise RuntimeError(f"NOTICE_SUBJECTS must be a JSON object with keys from {sorted(NOTICE_KINDS)}")
    if not all(isinstance(v, str) and re.search(r"\w", v) for v in data.values()):
        raise RuntimeError("NOTICE_SUBJECTS values must be subjects")
    return data


@dataclass(frozen=True)
class Config:
    client_id: str
    client_secret: str
    refresh_token: str
    sheet_id: str
    accounts: AccountMap
    notice_senders: tuple[str, ...]
    notice_subjects: dict[str, str]
    statement_senders: tuple[str, ...]
    statement_subjects: tuple[str, ...]
    source_label: str
    """Names the bank in the notes of the rows this service writes."""
    ledger_tab: str
    rates_tab: str
    start_date: date
    """Emails older than this are never read, whatever the lookback."""
    notices_lookback_days: int = 7
    statements_lookback_days: int = 10
    dry_run: bool = True

    @classmethod
    def from_env(cls) -> "Config":
        return cls(
            client_id=_require("GOOGLE_CLIENT_ID"),
            client_secret=_require("GOOGLE_CLIENT_SECRET"),
            refresh_token=_require("GOOGLE_REFRESH_TOKEN"),
            sheet_id=_require("LEDGER_SHEET_ID"),
            accounts=parse_account_map(_require("ACCOUNT_MAP")),
            notice_senders=parse_senders("NOTICE_SENDERS", _require("NOTICE_SENDERS")),
            notice_subjects=parse_notice_subjects(_require("NOTICE_SUBJECTS")),
            statement_senders=parse_senders("STATEMENT_SENDERS", _require("STATEMENT_SENDERS")),
            statement_subjects=parse_list("STATEMENT_SUBJECTS", _require("STATEMENT_SUBJECTS")),
            source_label=_require("SOURCE_LABEL"),
            ledger_tab=_require("LEDGER_TAB"),
            rates_tab=_require("RATES_TAB"),
            start_date=date.fromisoformat(_require("START_DATE")),
            notices_lookback_days=_int("NOTICES_LOOKBACK_DAYS", 7),
            statements_lookback_days=_int("STATEMENTS_LOOKBACK_DAYS", 10),
            # Fail safe: only an explicit "0" writes to the sheet.
            dry_run=os.environ.get("DRY_RUN", "").strip().lower()
            not in {"0", "false", "no"},
        )
