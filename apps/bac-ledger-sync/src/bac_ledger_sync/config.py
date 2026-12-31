"""Configuration, sourced entirely from the environment.

This repo is public: the sheet id, the account map and the Google credentials
arrive as a Kubernetes Secret projected from Vault (ADR-007), never from git.
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from datetime import date, datetime
from zoneinfo import ZoneInfo

TZ = ZoneInfo("America/Costa_Rica")
CURRENCIES = {"USD", "CRC"}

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


@dataclass(frozen=True)
class Config:
    client_id: str
    client_secret: str
    refresh_token: str
    sheet_id: str
    accounts: AccountMap
    start_date: date
    """Emails older than this are never read, whatever the lookback."""
    ledger_tab: str = "Transacciones"
    rates_tab: str = "Tipo de cambio"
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
            start_date=date.fromisoformat(_require("START_DATE")),
            ledger_tab=os.environ.get("LEDGER_TAB", "").strip() or "Transacciones",
            rates_tab=os.environ.get("RATES_TAB", "").strip() or "Tipo de cambio",
            notices_lookback_days=_int("NOTICES_LOOKBACK_DAYS", 7),
            statements_lookback_days=_int("STATEMENTS_LOOKBACK_DAYS", 10),
            # Fail safe: only an explicit "0" writes to the sheet.
            dry_run=os.environ.get("DRY_RUN", "").strip().lower()
            not in {"0", "false", "no"},
        )
