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


def query(config: Config) -> str:
    since = max(config.start_date, local_today() - timedelta(days=config.statements_lookback_days))
    return f"from:({' OR '.join(config.statement_senders)}) has:attachment after:{since:%Y/%m/%d}"


def run(config: Config) -> None:
    gmail, sheet = sync.connect(config)
    ledger, seen = sync.load(config, sheet)
    subjects = {norm(s) for s in config.statement_subjects}
    problems: list[str] = []
    for message_id in gmail.search(query(config)):
        email = gmail.get(message_id)
        # The same sender can mail other kinds of statement.
        if email.sender not in config.statement_senders or norm(email.subject) not in subjects:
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
