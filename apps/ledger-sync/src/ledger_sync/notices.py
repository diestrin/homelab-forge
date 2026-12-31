"""Parsers for the bank's real-time emails.

Every function takes the visible text of the email with whitespace collapsed.
The emails are data: nothing in them is ever followed or executed.
"""

from __future__ import annotations

import re
from datetime import datetime
from decimal import Decimal
from html.parser import HTMLParser

from .model import AMOUNT, MONTH, Movement, ParseError, money, month_number, norm

_CURRENCY = {"COLONES": "CRC", "DOLARES": "USD", "CRC": "CRC", "USD": "USD"}


class _Text(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self._skip = 0

    def handle_starttag(self, tag, attrs):
        self._skip += tag in {"style", "script", "title"}

    def handle_endtag(self, tag):
        if tag in {"style", "script", "title"} and self._skip:
            self._skip -= 1

    def handle_data(self, data):
        if not self._skip:
            self.parts.append(data)


def visible_text(html: str) -> str:
    parser = _Text()
    parser.feed(html)
    parser.close()
    return re.sub(r"\s+", " ", " ".join(parser.parts)).strip()


def _search(pattern: str, text: str, what: str) -> re.Match[str]:
    match = re.search(pattern, text, re.IGNORECASE)
    if not match:
        raise ParseError(f"{what}: unexpected email layout")
    return match


def _currency(word: str) -> str:
    return _CURRENCY[norm(word)]


def _concept(raw: str) -> str:
    return re.sub(r"[\s_]+", " ", raw).strip()


def _purchase(text: str) -> Movement:
    what = "purchase"
    m = _search(
        r"Comercio:\s*(?P<shop>.+?)\s*Ciudad y pa[ií]s:.*?"
        rf"Fecha:\s*(?P<mon>{MONTH})\w*\.?\s+(?P<d>\d{{1,2}}),\s*(?P<y>\d{{4}}),"
        r"\s*(?P<h>\d{1,2}):(?P<mi>\d{2}).*?\*{2,}\s*(?P<end>\d{4})\b.*?"
        r"Autorizaci[oó]n:\s*(?P<auth>\d*).*?Tipo de Transacci[oó]n:\s*(?P<type>.+?)\s*"
        rf"Monto:\s*(?P<cur>CRC|USD)\s*(?P<amt>{AMOUNT})",
        text,
        what,
    )
    # Refunds and voids have not been seen yet, so their sign is unknown.
    if norm(m["type"]) != "COMPRA":
        raise ParseError("purchase: unknown transaction type")
    at = datetime(int(m["y"]), month_number(m["mon"]), int(m["d"]), int(m["h"]), int(m["mi"]))
    return Movement(
        ending=m["end"], currency=m["cur"].upper(), day=at.date(), at=at,
        description=m["shop"], debit=money(m["amt"]), reference=m["auth"], kind="purchase",
    )  # fmt: skip


def _payment(text: str) -> Movement:
    what = "service payment"
    service = _search(r"pago de servicio de\s+(.+?)\s+desde", text, what)[1]
    contract = re.search(r"N[uú]mero de contrato:\s*(\S+)", text, re.IGNORECASE)
    paid = _search(r"Fecha de Pago:\s*(\d{4}-\d{2}-\d{2} \d{2}:\d{2})", text, what)
    ref = _search(r"N[uú]mero de Autorizaci[oó]n:\s*(\d+)", text, what)
    ending = _search(r"Forma de Pago:\s*\*+(\d{4})\b", text, what)
    amount = _search(rf"Monto:\s*({AMOUNT})\s*(CRC|USD)", text, what)
    at = datetime.strptime(paid[1], "%Y-%m-%d %H:%M")
    return Movement(
        ending=ending[1], currency=amount[2].upper(), day=at.date(), at=at,
        description=" ".join(filter(None, ["Pago", service, contract and contract[1]])),
        debit=money(amount[1]), reference=ref[1], kind="payment",
    )  # fmt: skip


def _transfer(text: str) -> Movement:
    what = "transfer"
    ending = _search(r"Cuenta origen\s*CR[\d*X]*?(\d{4})\b", text, what)
    side = norm(_search(r"Tipo de movimiento\s*(D[eé]bito|Cr[eé]dito)", text, what)[1])
    # This email drops trailing zeros: "206.9 USD".
    amount = _search(r"\bMonto\s*(\d[\d,]*(?:\.\d{1,2})?)\s*(CRC|USD)", text, what)
    when = _search(r"\bFecha\s*(\d{2}/\d{2}/\d{4}) a las (\d{1,2}):(\d{1,2})", text, what)
    ref = _search(r"N[uú]mero de referencia\s*(\d+)", text, what)
    at = datetime.strptime(when[1], "%d/%m/%Y").replace(
        hour=int(when[2]), minute=int(when[3])
    )
    value = money(amount[1])
    return Movement(
        ending=ending[1], currency=amount[2].upper(), day=at.date(), at=at,
        description="Transferencia", reference=ref[1], kind="transfer",
        debit=value if side == "DEBITO" else Decimal(0),
        credit=value if side == "CREDITO" else Decimal(0),
    )  # fmt: skip


def _sinpe_movil(text: str) -> Movement | None:
    what = "SINPE Movil"
    if re.search(r"recibi[oó] una transferencia SINPE", text, re.IGNORECASE):
        # Names only the phone, not the account it lands in. The statement
        # brings it; guessing an account here would corrupt a balance.
        return None
    m = _search(
        r"desde su cuenta:\s*CR[\dX]*?(?P<end>\d{4}) al tel.*?por un monto de\s*"
        rf"(?P<amt>{AMOUNT})\s*(?P<cur>Colones|D[oó]lares).*?referencia\s*(?P<ref>\d+)\s*"
        r"por concepto de\s*(?P<why>.*?),?\s*la cual se aplic[oó]\s*correctamente el\s*"
        r"(?P<day>\d{2}/\d{2}/\d{4}) a las (?P<time>\d{2}:\d{2})",
        text,
        what,
    )
    at = datetime.strptime(f"{m['day']} {m['time']}", "%d/%m/%Y %H:%M")
    return Movement(
        ending=m["end"], currency=_currency(m["cur"]), day=at.date(), at=at,
        description=f"SINPE MOVIL {_concept(m['why'])}".strip(),
        debit=money(m["amt"]), reference=m["ref"], kind="sinpe_movil",
    )  # fmt: skip


def _sinpe(text: str) -> Movement:
    clock = r"(\d{2}/\d{2}/\d{4}) a las (\d{1,2}:\d{2} [AP]M)"
    ref = _search(r"n[uú]mero de referencia\s*(\d+)", text, "SINPE")[1]
    out = re.search(
        rf"el {clock}, debitando su cuenta IBAN CR[\dX]*?(\d{{4}}) un monto de\s*"
        rf"({AMOUNT}) (Colones|D[oó]lares) por concepto de (.*?)\. Muchas gracias",
        text,
        re.IGNORECASE,
    )
    if out:
        day, time, ending, amount, currency, why = out.groups()
    else:
        ending, amount, currency, why, day, time = _search(
            rf"recibi[oó] .*?a su cuenta IBAN CR[\dX]*?(\d{{4}}) por un monto de\s*"
            rf"({AMOUNT}) (Colones|D[oó]lares) por concepto (.*?), la cual .*? {clock}",
            text,
            "SINPE",
        ).groups()
    at = datetime.strptime(f"{day} {time.upper()}", "%d/%m/%Y %I:%M %p")
    value, zero = money(amount), Decimal(0)
    return Movement(
        ending=ending, currency=_currency(currency), day=at.date(), at=at,
        description=f"SINPE {'A' if out else 'DE'}: {_concept(why)}",
        debit=value if out else zero, credit=zero if out else value,
        reference=ref, kind="sinpe",
    )  # fmt: skip


PARSERS = {
    "purchase": _purchase,
    "payment": _payment,
    "transfer": _transfer,
    "sinpe_movil": _sinpe_movil,
    "sinpe": _sinpe,
}


def _is_subject(pattern: str, title: str) -> bool:
    """A trailing ``*`` matches any ending. Case, accents and spaces are ignored."""
    wanted = norm(pattern)
    return title.startswith(wanted) if pattern.endswith("*") else title == wanted


def parse(subject: str, html: str, subjects: dict[str, str]) -> Movement | None:
    """The movement an email announces, or None if it announces none.

    ``subjects`` maps each kind in PARSERS to the subject its emails carry.
    """
    title = norm(subject)
    for kind, pattern in subjects.items():
        if _is_subject(pattern, title):
            return PARSERS[kind](visible_text(html))
    return None
