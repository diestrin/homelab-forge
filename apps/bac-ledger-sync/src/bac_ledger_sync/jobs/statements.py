"""Daily: monthly PDF statements -> confirmed rows."""

from __future__ import annotations

import logging
from datetime import timedelta

from .. import sync
from ..config import Config, local_today
from ..ledger import UnknownAccount
from ..model import ParseError, norm
from ..statements import parse, pdf_to_text

log = logging.getLogger(__name__)

SENDERS = ("estadosdecuenta@baccredomatic.cr", "estadodecuenta@baccredomatic.cr")
#: The same sender also mails pension statements.
SUBJECTS = {"ESTADODECUENTADECUENTASBANCARIAS", "ESTADODECUENTATARJETADECREDITO"}


def query(config: Config) -> str:
    since = max(config.start_date, local_today() - timedelta(days=config.statements_lookback_days))
    return f"from:({' OR '.join(SENDERS)}) has:attachment after:{since:%Y/%m/%d}"


def run(config: Config) -> None:
    gmail, sheet = sync.connect(config)
    ledger, seen = sync.load(config, sheet)
    problems: list[str] = []
    for message_id in gmail.search(query(config)):
        email = gmail.get(message_id)
        if email.sender not in SENDERS or norm(email.subject) not in SUBJECTS:
            continue
        for attachment in email.pdfs:
            try:
                statements = parse(pdf_to_text(gmail.attachment(message_id, attachment)))
            except ParseError as exc:
                log.warning("statement in email %s not loaded: %s", message_id, exc)
                problems.append(str(exc))
                continue
            for statement in statements:
                try:
                    ledger.add_statement(statement)
                except UnknownAccount as exc:
                    log.warning("part of email %s not loaded: %s", message_id, exc)
                    problems.append(str(exc))
    sync.save(config, sheet, ledger, seen)
    sync.finish(problems)
