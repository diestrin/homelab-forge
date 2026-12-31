"""What both jobs share: load the ledger, then save it safely."""

from __future__ import annotations

import logging

from .config import Config
from .google import Gmail, Session, Sheet
from .ledger import Ledger

log = logging.getLogger(__name__)

#: Blank rows left over when the table has to grow, so it rarely does.
SPARE_ROWS = 500


class SheetChanged(RuntimeError):
    """Someone edited the ledger during the run; the next run starts over."""


class PartialFailure(RuntimeError):
    """Everything readable was saved, but something needs a person."""


def connect(config: Config) -> tuple[Gmail, Sheet]:
    session = Session(config.client_id, config.client_secret, config.refresh_token)
    return Gmail(session), Sheet(session, config.sheet_id)


def _cells(config: Config) -> str:
    return f"'{config.ledger_tab}'!A:N"


def load(config: Config, sheet: Sheet) -> tuple[Ledger, list[list]]:
    values = sheet.read(_cells(config))
    rates = sheet.read(f"'{config.rates_tab}'!A:B")
    return Ledger.load(values, rates, config.accounts, config.source_label), values


def save(config: Config, sheet: Sheet, ledger: Ledger, seen: list[list]) -> None:
    ledger.number_new_rows()
    changed = ledger.changed()
    if config.dry_run:
        log.info("dry run, nothing written: %s", ledger.report)
        return
    if ledger.new or changed:
        # Rows are addressed by number, so a sort or an insert made meanwhile
        # would send a write to the wrong row.
        if sheet.read(_cells(config)) != seen:
            raise SheetChanged("the ledger changed during the run; nothing was written")
        missing = ledger.last_row + len(ledger.new) - sheet.row_count(config.ledger_tab)
        if missing > 0:
            sheet.insert_rows(config.ledger_tab, ledger.last_row, missing + SPARE_ROWS)
        blocks = {
            f"'{config.ledger_tab}'!A{row.number}:N{row.number}": [row.cells()]
            for row in changed
        }
        if ledger.new:
            first, last = ledger.new[0].number, ledger.new[-1].number
            blocks[f"'{config.ledger_tab}'!A{first}:N{last}"] = [r.cells() for r in ledger.new]
        sheet.write(blocks)
    log.info("saved: %s", ledger.report)


def finish(problems: list[str]) -> None:
    if problems:
        raise PartialFailure("; ".join(sorted(set(problems))))
