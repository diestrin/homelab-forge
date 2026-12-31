"""The ledger tab: what is already in it, and what a run changes.

Nothing is ever deleted. A run fills blank rows below the data, and rewrites
only rows this service added itself (their note carries the email id).

Columns A-N: Semana, Fecha, Referencia, Código, Descripción, Débito, Crédito,
Balance, Débito en dólares, Cuenta, Moneda, Categoría, Notas, Tipo de cambio.
"""

from __future__ import annotations

import re
from bisect import bisect_right
from collections import Counter
from dataclasses import dataclass, field, replace
from datetime import date, datetime, timedelta
from decimal import Decimal

from .config import AccountMap
from .model import Movement, norm, same_name
from .statements import Statement

_EPOCH = date(1899, 12, 30)
_WIDTH = 14
_CENT = Decimal("0.01")

#: The bank converts at its own rate, a few percent off the market rate.
CONVERTED_TOLERANCE = Decimal("0.06")
#: A purchase can post days after the card was used.
MATCH_DAYS = 4

_PROVISIONAL = re.compile(r"^Provisional (?:.*? )?(\d{4}-\d{2}-\d{2} \d{2}:\d{2})")
_MAIL = re.compile(r" ?\[correo ([0-9a-f,]+)\]")
_REVIEW = "Revisar, no apareció en el estado de cuenta"
_INTERNAL = re.compile(r"Movimiento interno[^.]*")


class UnknownAccount(ValueError):
    """An account or card ending that ACCOUNT_MAP does not list."""


def _decimal(value: object) -> Decimal:
    if isinstance(value, (int, float)):
        return Decimal(str(round(value, 2)))
    return Decimal(0)


def _day(value: object) -> date | None:
    return _EPOCH + timedelta(days=int(value)) if isinstance(value, (int, float)) else None


def _text(value: object) -> str:
    """Force text, so a reference keeps its zeros and nothing runs as a formula."""
    return f"'{value}" if value else ""


@dataclass
class Row:
    number: int
    day: date | None
    reference: str
    description: str
    debit: Decimal
    credit: Decimal
    account: str
    category: str
    note: str
    balance: Decimal = Decimal(0)
    currency: str = ""
    rate: Decimal | None = None
    dirty: bool = False

    @property
    def mail_ids(self) -> list[str]:
        found = _MAIL.search(self.note)
        return found[1].split(",") if found else []

    @property
    def provisional_at(self) -> datetime | None:
        found = _PROVISIONAL.match(self.note)
        return datetime.strptime(found[1], "%Y-%m-%d %H:%M") if found else None

    @property
    def key(self) -> tuple:
        return (self.account, self.day, self.reference, self.debit, self.credit)

    def add_mail(self, message_id: str) -> None:
        ids = ",".join([*self.mail_ids, message_id])
        if _MAIL.search(self.note):
            self.note = _MAIL.sub(f" [correo {ids}]", self.note)
        else:
            self.note = f"{self.note} [correo {ids}]".strip()
        self.dirty = True

    def cells(self) -> list:
        n = self.number
        return [
            f"=CONCAT(YEAR(B{n}), WEEKNUM(B{n}))",
            self.day.isoformat(),
            _text(self.reference),
            "",
            _text(self.description),
            float(self.debit),
            float(self.credit),
            float(self.balance),
            f'=IF(K{n} = "USD", F{n}, F{n}/N{n})',
            _text(self.account),
            self.currency,
            _text(self.category),
            _text(self.note),
            float(self.rate) if self.rate else "",
        ]


@dataclass
class Report:
    added: int = 0
    confirmed: int = 0
    merged: int = 0
    already: int = 0
    flagged: int = 0

    def __str__(self) -> str:
        return " ".join(f"{k}={v}" for k, v in vars(self).items())


@dataclass
class Ledger:
    rows: list[Row]
    accounts: AccountMap
    rates: list[tuple[date, Decimal]]
    last_row: int
    source: str
    """Label that names the bank in the notes."""
    new: list[Row] = field(default_factory=list)
    report: Report = field(default_factory=Report)

    @classmethod
    def load(
        cls, values: list[list], rates: list[list], accounts: AccountMap, source: str
    ) -> "Ledger":
        """``values`` is the tab from its header row, ``rates`` columns A:B."""
        rows, last = [], 1
        for number, raw in enumerate(values[1:], 2):
            r = [*raw, *[""] * (_WIDTH - len(raw))]
            if not any(r[1:8]):  # blank rows keep their formulas
                continue
            last = number
            rows.append(Row(
                number=number, day=_day(r[1]), reference=str(r[2]).strip(),
                description=str(r[4]), debit=_decimal(r[5]), credit=_decimal(r[6]),
                balance=_decimal(r[7]), account=str(r[9]), currency=str(r[10]),
                category=str(r[11]), note=str(r[12]),
                rate=Decimal(str(r[13])) if isinstance(r[13], (int, float)) else None,
            ))  # fmt: skip
        table = sorted(
            (_day(r[0]), Decimal(str(r[1])))
            for r in rates
            if len(r) > 1 and _day(r[0]) and isinstance(r[1], (int, float)) and r[1] > 0
        )
        return cls(rows, accounts, table, last, source)

    # -- lookups --

    def _account(self, ending: str, currency: str) -> tuple[str, str] | None:
        """Sheet name and currency of the account, or None if it is ignored."""
        if ending not in self.accounts:
            raise UnknownAccount("an account or card ending is missing from ACCOUNT_MAP")
        names = self.accounts[ending]
        if names is None:
            return None
        if currency in names:
            return names[currency], currency
        if len(names) == 1:
            return next((name, cur) for cur, name in names.items())
        raise UnknownAccount("an account in ACCOUNT_MAP lacks one of its currencies")

    def _rate(self, day: date) -> Decimal:
        position = bisect_right([d for d, _ in self.rates], day)
        if not position:
            raise RuntimeError("no exchange rate for a movement; check the rates tab")
        return self.rates[position - 1][1]

    def _learn(self, description: str) -> tuple[str, str]:
        """Category and 'Movimiento interno' note this description always had.

        Only an unanimous history counts: a wrong category is worse than an
        empty one, which the summary tab shows as pending.
        """
        name = norm(description)
        history = [r for r in self.rows if norm(r.description) == name]
        if not history:
            history = [r for r in self.rows if same_name(r.description, description)]
        history = history[-20:]
        categories = {r.category for r in history}
        notes = {m[0] if (m := _INTERNAL.search(r.note)) else "" for r in history}
        return (
            categories.pop() if len(categories) == 1 else "",
            notes.pop() if len(notes) == 1 else "",
        )

    def _append(self, m: Movement, account: str, currency: str, note: str) -> Row:
        category, internal = self._learn(m.description)
        row = Row(
            number=0, day=m.day, reference=m.reference, description=m.description,
            debit=m.debit, credit=m.credit, balance=m.balance, account=account,
            currency=currency, category=category, note=". ".join(filter(None, [note, internal])),
            rate=self._rate(m.day) if currency == "CRC" else None,
        )  # fmt: skip
        self.rows.append(row)
        self.new.append(row)
        self.report.added += 1
        return row

    # -- notices --

    def add_notice(self, m: Movement) -> None:
        if any(m.message_id in r.mail_ids for r in self.rows):
            self.report.already += 1
            return
        target = self._account(m.ending, m.currency)
        if target is None:
            return
        account, currency = target
        converted = currency != m.currency
        if converted:
            m = _convert(m, currency, self._rate(m.day))

        twin = self._twin(m, account)
        if twin:
            self._merge(twin, m)
            return
        # The statement may already be loaded when the service first runs, or
        # when an email arrives late.
        loaded = [r for r in self.rows if not r.provisional_at and not r.mail_ids]
        row = _closest(m, account, loaded, converted or m.kind == "sinpe_movil")
        if row:
            row.add_mail(m.message_id)
            self.report.already += 1
            return
        note = f"Provisional {self.source} {m.at:%Y-%m-%d %H:%M} [correo {m.message_id}]"
        self._append(m, account, currency, note)

    def _twin(self, m: Movement, account: str) -> Row | None:
        """The bank can send two emails for one SINPE Móvil: the SINPE notice in
        colones and a 'Transferencia' with the exact amount in the account's
        currency."""
        if m.kind not in {"sinpe_movil", "transfer"}:
            return None
        for row in self.rows:
            if row.account != account or not row.provisional_at or len(row.mail_ids) > 1:
                continue
            is_sinpe = row.description.startswith("SINPE MOVIL")
            is_transfer = row.description == "Transferencia"
            if not (is_transfer if m.kind == "sinpe_movil" else is_sinpe):
                continue
            near = abs(row.provisional_at - m.at) <= timedelta(minutes=10)
            if near and _amounts_match(row, m, CONVERTED_TOLERANCE):
                return row
        return None

    def _merge(self, row: Row, m: Movement) -> None:
        if m.kind == "transfer":
            row.debit, row.credit, row.reference = m.debit, m.credit, m.reference
        else:
            row.description = m.description
            category, internal = self._learn_other(row, m.description)
            row.category = row.category or category
            if internal and internal not in row.note:
                row.note = f"{row.note}. {internal}"
        row.add_mail(m.message_id)
        self.report.merged += 1

    def _learn_other(self, row: Row, description: str) -> tuple[str, str]:
        rows, self.rows = self.rows, [r for r in self.rows if r is not row]
        try:
            return self._learn(description)
        finally:
            self.rows = rows

    # -- statements --

    def add_statement(self, statement: Statement) -> None:
        if statement.ending in self.accounts and self.accounts[statement.ending] is None:
            return
        # Resolve every account first, so an unknown one changes nothing.
        targets = [self._account(statement.ending, m.currency) for m in statement.movements]
        note = f"Est. {self.source} {statement.period}"
        settled = Counter(r.key for r in self.rows if not r.provisional_at)
        pending = [r for r in self.rows if r.provisional_at]
        touched = set()

        for m, target in zip(statement.movements, targets):
            account, currency = target
            touched.add(account)
            key = (account, m.day, m.reference, m.debit, m.credit)
            if settled[key]:
                settled[key] -= 1
                self.report.already += 1
                continue
            row = _closest(m, account, pending, True)
            if row:
                pending.remove(row)
                self._confirm(row, m, note)
            else:
                suffix = ". Intereses de tarjeta" if m.interest else ""
                self._append(m, account, currency, note + suffix)

        for row in pending:
            overdue = row.day <= statement.cutoff - timedelta(days=MATCH_DAYS)
            if row.account in touched and overdue and _REVIEW not in row.note:
                row.note = f"{row.note}. {_REVIEW}"
                row.dirty = True
                self.report.flagged += 1

    def _confirm(self, row: Row, m: Movement, note: str) -> None:
        row.note = _PROVISIONAL.sub(lambda _: note, row.note).replace(f". {_REVIEW}", "")
        category, internal = self._learn_other(row, m.description)
        row.category = row.category or category
        if internal and internal not in row.note:
            row.note = f"{row.note}. {internal}"
        row.day, row.reference, row.description = m.day, m.reference, m.description
        row.debit, row.credit, row.balance = m.debit, m.credit, m.balance
        row.dirty = True
        self.report.confirmed += 1

    # -- output --

    def number_new_rows(self) -> None:
        self.new.sort(key=lambda r: r.day)
        for offset, row in enumerate(self.new, 1):
            row.number = self.last_row + offset

    def changed(self) -> list[Row]:
        fresh = {id(r) for r in self.new}
        return [r for r in self.rows if r.dirty and id(r) not in fresh]


def _convert(m: Movement, currency: str, rate: Decimal) -> Movement:
    def change(value: Decimal) -> Decimal:
        return (value / rate if currency == "USD" else value * rate).quantize(_CENT)

    return replace(m, currency=currency, debit=change(m.debit), credit=change(m.credit))


def _amounts_match(row: Row, m: Movement, tolerance: Decimal) -> bool:
    if bool(row.debit) != bool(m.debit):
        return False
    a, b = (row.debit, m.debit) if m.debit else (row.credit, m.credit)
    return abs(a - b) <= max(tolerance * max(a, b), _CENT if tolerance else Decimal(0))


def _closest(m: Movement, account: str, rows: list[Row], converted: bool) -> Row | None:
    """The row that is this same movement seen through the other source."""
    tolerance = CONVERTED_TOLERANCE if converted else Decimal(0)
    best = None
    for row in rows:
        if row.account != account or row.day is None:
            continue
        days = abs((row.day - m.day).days)
        if days > MATCH_DAYS or not _amounts_match(row, m, tolerance):
            continue
        same_reference = bool(m.reference) and row.reference == m.reference
        named = same_name(row.description, m.description)
        transfer = _is_transfer(row.description) and _is_transfer(m.description)
        if not (same_reference or named or (transfer and days <= 1)):
            continue
        gap = abs((row.debit or row.credit) - (m.debit or m.credit))
        rank = (not same_reference, not named, days, gap)
        if best is None or rank < best[0]:
            best = (rank, row)
    return best[1] if best else None


def _is_transfer(description: str) -> bool:
    return bool(re.search(r"SINPE|^TEF |^Transferencia", description))
