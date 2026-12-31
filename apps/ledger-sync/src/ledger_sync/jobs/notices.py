"""Hourly: real-time bank emails -> provisional rows."""

from __future__ import annotations

import logging
from dataclasses import replace
from datetime import timedelta

from .. import sync
from ..config import Config, local_today
from ..ledger import UnknownAccount
from ..model import ParseError
from ..notices import parse

log = logging.getLogger(__name__)


def query(config: Config) -> str:
    since = max(config.start_date, local_today() - timedelta(days=config.notices_lookback_days))
    return f"from:({' OR '.join(config.notice_senders)}) after:{since:%Y/%m/%d}"


def run(config: Config) -> None:
    gmail, sheet = sync.connect(config)
    ledger, seen = sync.load(config, sheet)
    done = {i for row in ledger.rows for i in row.mail_ids}
    problems: list[str] = []
    for message_id in gmail.search(query(config)):
        if message_id in done:
            continue
        email = gmail.get(message_id)
        if email.sender not in config.notice_senders:
            continue
        try:
            movement = parse(email.subject, email.html, config.notice_subjects)
            if movement and movement.day >= config.start_date:
                ledger.add_notice(replace(movement, message_id=message_id))
        except (ParseError, UnknownAccount) as exc:
            log.warning("email %s skipped: %s", message_id, exc)
            problems.append(str(exc))
    sync.save(config, sheet, ledger, seen)
    sync.finish(problems)
