"""Parsers for the monthly PDF statements, via ``pdftotext -layout``.

A statement is the source of truth, so each one must prove it was read whole:
bank accounts against their opening and closing balances, cards against the
printed total of every section. Any mismatch raises and nothing is loaded.
"""

from __future__ import annotations

import re
import subprocess
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from .model import AMOUNT, MONTH, Movement, ParseError, money, month_number

ZERO = Decimal(0)
_SIGNED = rf"{AMOUNT}-?"


@dataclass(frozen=True)
class Statement:
    ending: str
    cutoff: date
    movements: list[Movement]

    @property
    def period(self) -> str:
        return self.cutoff.strftime("%Y-%m")


def pdf_to_text(pdf: bytes) -> str:
    result = subprocess.run(
        ["pdftotext", "-layout", "-enc", "UTF-8", "-", "-"],
        input=pdf, capture_output=True, timeout=60, check=False,
    )  # fmt: skip
    if result.returncode:
        raise ParseError("pdftotext could not read the statement")
    return result.stdout.decode("utf-8")


def parse(text: str) -> list[Statement]:
    if re.search(r"N[uú]mero de cuenta:\s*\*+\d{4}", text):
        return _cards(text)
    if "Cuenta IBAN:" in text:
        return _bank(text)
    raise ParseError("not a bank or card statement")


# --- bank accounts -----------------------------------------------------------

_BANK_ROW = re.compile(
    rf"^\s*(?P<ref>\d{{9}})\s+(?P<mon>{MONTH})/(?P<d>\d{{2}})\s+(?P<desc>\S.*?)\s+"
    r"(?P<amt>[\d,]*\.\d{2})\s*$"
)

# Count and sum of debits, count and sum of credits, then the average, opening
# and closing balances. Amounts under one print without the zero (".29").
_BANK_SUMMARY = re.compile(
    r"\s*\d+\s+(X)\s+\d+\s+(X)\s+X\s+(X)\s+(X)\s*".replace("X", r"[\d,]*\.\d{2}-?")
)


def _bank(text: str) -> list[Statement]:
    cut = re.search(rf"\b(\d{{2}})/({MONTH})/(\d{{2}})\b", text)
    if not cut:
        raise ParseError("bank statement: no cut-off date")
    cutoff = date(2000 + int(cut[3]), month_number(cut[2]), int(cut[1]))

    found = []
    for block in re.split(r"(?=Cuenta IBAN:)", text)[1:]:
        lines = block.splitlines()
        ending = re.sub(r"\s", "", lines[0].split(":", 1)[1])[:22][-4:]
        currency = "USD" if re.search(r"Moneda:.*DOLLAR", block) else "CRC"
        found.append(_bank_account(lines, ending, currency, cutoff))
    return found


def _bank_account(lines: list[str], ending: str, currency: str, cutoff: date) -> Statement:
    summary = None
    boundary = None
    movements: list[Movement] = []
    for line in lines:
        if summary is None:
            totals = _BANK_SUMMARY.fullmatch(line)
            if totals:
                summary = [money(v) for v in totals.groups()]
                balance = summary[2]
            continue
        if "NO. REFERENCIA" in line:
            # Amounts are right-aligned under their header; the midpoint
            # between both header ends tells a debit from a credit.
            debit_end = line.index("DÉBITOS") + len("DÉBITOS")
            boundary = (debit_end + line.index("CRÉDITOS") + len("CRÉDITOS")) / 2
            continue
        row = _BANK_ROW.match(line)
        if not row:
            continue
        if boundary is None:
            raise ParseError("bank statement: movement before its header")
        amount = money(row["amt"])
        is_debit = row.end("amt") <= boundary
        balance += -amount if is_debit else amount
        month = month_number(row["mon"])
        year = cutoff.year - (month > cutoff.month)
        movements.append(Movement(
            ending=ending, currency=currency, day=date(year, month, int(row["d"])),
            description=_shop(row["desc"]), reference=row["ref"],
            debit=amount if is_debit else ZERO, credit=ZERO if is_debit else amount,
            balance=balance,
        ))  # fmt: skip

    if summary is None:
        raise ParseError("bank statement: account without a summary")
    debits, credits, _, closing = summary
    if (
        sum((m.debit for m in movements), ZERO) != debits
        or sum((m.credit for m in movements), ZERO) != credits
        or (movements and balance != closing)
    ):
        raise ParseError("bank statement: movements do not add up to its balance")
    return Statement(ending, cutoff, movements)


def _shop(raw: str) -> str:
    """'BURGER PLACE__________SAN JOSE' -> 'BURGER PLACE'.

    Card purchases carry a 22-character name followed by the city.
    """
    if "SINPE" not in raw and re.search(r"_\s*[^\s_]", raw):
        raw = raw.rsplit("_", 1)[0]
    elif raw.endswith("SAN JOSE") and len(raw) == 30:
        raw = raw[:22]
    return re.sub(r"[\s_]+", " ", raw).strip()


# --- credit cards ------------------------------------------------------------

_DAY = rf"(?P<d>\d{{1,2}})-(?P<mon>{MONTH})-(?P<y>\d{{2}})"
_PAYMENT = re.compile(rf"^\s*(?P<ref>\d{{10,}})\s+{_DAY}\s+(?P<desc>\S.*?)\s+(?P<amts>{_SIGNED}(?:\s+{_SIGNED})*)\s*$")
_CHARGE = re.compile(rf"^\s*(?:(?P<ref>\d{{10,}})\s+)?{_DAY}\s+(?P<desc>\S.*?)\s+(?P<cur>CRC|USD)\s+(?P<amt>{_SIGNED})\s*$")
_INSTALMENT = re.compile(rf"^\s*{_DAY}\s+(?P<ref>\d{{10,}})\s+(?P<desc>\S.*?)\s+(?P<amt>{_SIGNED})\s*$")


def _day(m: re.Match[str]) -> date:
    return date(2000 + int(m["y"]), month_number(m["mon"]), int(m["d"]))


def _cards(text: str) -> list[Statement]:
    blocks = re.split(r"(?=N[uú]mero de cuenta:\s*\*+\d{4})", text)[1:]
    return [_card(block) for block in blocks]


def _card(block: str) -> Statement:
    ending = re.match(r"N[uú]mero de cuenta:\s*\*+(\d{4})", block)[1]
    cut = re.search(rf"Fecha de corte:\s*{_DAY}", block)
    if not cut:
        raise ParseError("card statement: no cut-off date")
    cutoff = _day(cut)

    section = ""
    columns: list[int] = []
    movements: list[Movement] = []
    sums: dict[str, dict[str, Decimal]] = {}
    totals: dict[str, dict[str, Decimal]] = {}
    interest = {"CRC": ZERO, "USD": ZERO}

    def add(m: re.Match[str], currency: str, amount: Decimal, description: str) -> None:
        sums.setdefault(section, {"CRC": ZERO, "USD": ZERO})[currency] += amount
        movements.append(Movement(
            ending=ending, currency=currency, day=_day(m), description=description,
            reference=m["ref"] or "", debit=max(amount, ZERO), credit=max(-amount, ZERO),
        ))  # fmt: skip

    for line in block.splitlines():
        header = re.match(r"\s*([A-G])\) ", line)
        if header:
            section = header[1]
            continue
        if re.search(r"Saldos al corte por rubro", line):
            section = ""
        elif "Otras líneas de financiamiento (" in line:
            section = "L"
        numbers = list(re.finditer(_SIGNED, line))

        if line.startswith("Saldo Anterior") and len(numbers) == 4:
            columns = [n.end() - n[0].endswith("-") for n in numbers]
        elif section and section != "L" and re.match(r"\s*Total\b", line) and len(numbers) >= 2:
            values = [money(n[0]) for n in numbers]
            half = len(values) // 2
            totals[section] = {"CRC": sum(values[:half], ZERO), "USD": sum(values[half:], ZERO)}
        elif section == "C" and len(numbers) == 2:
            # Financing interest is already inside the instalment, and overdue
            # interest was already charged on an earlier statement.
            if re.search("otras líneas de financiamiento|intereses vencidos", line):
                interest["CRC"] -= money(numbers[0][0])
                interest["USD"] -= money(numbers[1][0])
        elif section == "A" and (m := _PAYMENT.match(line)):
            if not columns:
                raise ParseError("card statement: payment before its header")
            split = {"CRC": ZERO, "USD": ZERO}
            for n in numbers:
                end = n.end() - n[0].endswith("-")
                nearest = min(range(4), key=lambda i: abs(columns[i] - end))
                split["CRC" if nearest < 2 else "USD"] += money(n[0])
            for currency, amount in split.items():
                if amount:
                    add(m, currency, amount, _squeeze(m["desc"]))
        elif section in {"B", "D", "E", "F", "G"} and (m := _CHARGE.match(line)):
            add(m, m["cur"], money(m["amt"]), _charge_name(m["desc"], section))
        elif section == "L" and (m := _INSTALMENT.match(line)):
            add(m, _line_currency(block, line), money(m["amt"]), _squeeze(m["desc"]))

    for letter, amounts in sums.items():
        if letter == "L":
            continue
        if letter not in totals or totals[letter] != amounts:
            raise ParseError(f"card statement: section {letter} does not match its total")
    for letter in totals.keys() - sums.keys() - {"C"}:
        if any(totals[letter].values()):
            raise ParseError(f"card statement: section {letter} was not read")
    if "C" not in totals:
        raise ParseError("card statement: no interest total")

    for currency in ("CRC", "USD"):
        amount = totals["C"][currency] + interest[currency]
        if amount:
            movements.append(Movement(
                ending=ending, currency=currency, day=cutoff, interest=True,
                description="INTERESES CORRIENTES DEL PERIODO",
                debit=max(amount, ZERO), credit=max(-amount, ZERO),
            ))  # fmt: skip
    return Statement(ending, cutoff, movements)


def _line_currency(block: str, line: str) -> str:
    """The 'Moneda' printed at the top of the financing line this row is in."""
    before = block[: block.index(line)]
    found = re.findall(r"^\s*Moneda\s+(CRC|USD)\b", before, re.MULTILINE)
    if not found:
        raise ParseError("card statement: financing line without currency")
    return found[-1]


def _squeeze(raw: str) -> str:
    return re.sub(r"\s+", " ", raw).strip()


def _charge_name(raw: str, section: str) -> str:
    parts = re.split(r"\s{2,}", raw.strip())
    # Purchases print the city in the next column. Other sections spill the
    # description itself into it.
    return _squeeze(parts[0] if section == "B" else "".join(parts))
