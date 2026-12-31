import json
from datetime import date

import pytest
from samples import bank
from test_notices import SUBJECT, SUBJECTS, purchase

from ledger_sync import sync
from ledger_sync.config import Config, parse_account_map, parse_notice_subjects, parse_senders
from ledger_sync.google import Email
from ledger_sync.jobs import notices, statements

SENDER = "avisos@bank.example"
BANK = "estados@bank.example"


class FakeGmail:
    def __init__(self, *emails):
        self.emails = {e.id: e for e in emails}

    def search(self, query):
        return list(self.emails)

    def get(self, message_id):
        return self.emails[message_id]

    def attachment(self, message_id, attachment_id):
        return attachment_id.encode()


class FakeSheet:
    """Two reads of the ledger per run; ``edited`` simulates a person."""

    def __init__(self, rows=3, edited=False):
        self.values = [["Semana"]]
        self.rows, self.edited = rows, edited
        self.writes, self.inserted, self.reads = [], [], 0

    def read(self, cells):
        if "Tasas" in cells:
            return [["Date", "Close"], [46000, 500]]
        self.reads += 1
        return [["Semana"], ["x"]] if self.edited and self.reads > 1 else self.values

    def row_count(self, tab):
        return self.rows

    def insert_rows(self, tab, after, count):
        self.inserted.append((after, count))

    def write(self, blocks):
        self.writes.append(blocks)


def config(**changes):
    values = dict(
        client_id="", client_secret="", refresh_token="", sheet_id="",
        accounts={"1111": {"USD": "Cuenta A"}, "2222": {"USD": "Cuenta B"}, "3333": None},
        notice_senders=(SENDER,), notice_subjects=SUBJECTS,
        statement_senders=(BANK,), statement_subjects=("Estado mensual (cuentas)",),
        source_label="BANCO", ledger_tab="Libro", rates_tab="Tasas",
        start_date=date(2026, 12, 1), dry_run=False,
    )  # fmt: skip
    return Config(**{**values, **changes})


def run(monkeypatch, job, sheet, *emails, **changes):
    monkeypatch.setattr(sync, "connect", lambda _: (FakeGmail(*emails), sheet))
    monkeypatch.setattr(statements, "pdf_to_text", lambda pdf: pdf.decode())
    job.run(config(**changes))


def bought(message_id="a1", sender=SENDER, html=None):
    return Email(message_id, sender, SUBJECT, html or purchase(), [])


def test_notices_writes_below_the_data(monkeypatch):
    sheet = FakeSheet()
    run(monkeypatch, notices, sheet, bought())
    ((cells, rows),) = sheet.writes[0].items()
    assert cells == "'Libro'!A2:N2"
    assert rows[0][9] == "'Cuenta A"


def test_dry_run_writes_nothing(monkeypatch):
    sheet = FakeSheet()
    run(monkeypatch, notices, sheet, bought(), dry_run=True)
    assert not sheet.writes


def test_an_edit_during_the_run_stops_the_write(monkeypatch):
    sheet = FakeSheet(edited=True)
    with pytest.raises(sync.SheetChanged):
        run(monkeypatch, notices, sheet, bought())
    assert not sheet.writes


def test_other_senders_are_ignored(monkeypatch):
    sheet = FakeSheet()
    run(monkeypatch, notices, sheet, bought(sender="x@example.com"))
    assert not sheet.writes


def test_one_unreadable_email_does_not_hide_the_rest(monkeypatch):
    sheet = FakeSheet()
    with pytest.raises(sync.PartialFailure):
        run(monkeypatch, notices, sheet, bought("a1", html="<p>?</p>"), bought("a2"))
    assert len(sheet.writes) == 1


def test_statement_grows_the_table_when_full(monkeypatch):
    sheet = FakeSheet(rows=3)
    email = Email("b1", BANK, "Estado mensual (cuentas)", "", [bank()])
    pension = Email("b2", BANK, "Otro estado", "", ["otro"])
    run(monkeypatch, statements, sheet, email, pension)
    assert sheet.inserted == [(1, 2 + sync.SPARE_ROWS)]
    assert list(sheet.writes[0]) == ["'Libro'!A2:N5"]


def test_statement_that_does_not_add_up_loads_nothing(monkeypatch):
    sheet = FakeSheet()
    subject = "Estado mensual (cuentas)"
    email = Email("b1", BANK, subject, "", [bank(closing="1.00")])
    with pytest.raises(sync.PartialFailure):
        run(monkeypatch, statements, sheet, email)
    assert not sheet.writes


@pytest.mark.parametrize("bad", ["no", "[]", "{}", '{"12": null}', '{"1111": {"EUR": "x"}}'])
def test_bad_account_map(bad):
    with pytest.raises(RuntimeError):
        parse_account_map(bad)


@pytest.mark.parametrize("bad", ["no", "[]", '"a@b.c"', '["a@b.c) OR (x"]', "[1]"])
def test_bad_senders(bad):
    with pytest.raises(RuntimeError):
        parse_senders("NOTICE_SENDERS", bad)


@pytest.mark.parametrize("bad", ["no", "{}", '{"other": "x"}', '{"purchase": "*"}'])
def test_bad_notice_subjects(bad):
    with pytest.raises(RuntimeError):
        parse_notice_subjects(bad)


def test_writes_only_when_dry_run_is_explicitly_off(monkeypatch):
    for name in ("GOOGLE_CLIENT_ID", "GOOGLE_CLIENT_SECRET", "GOOGLE_REFRESH_TOKEN", "LEDGER_SHEET_ID",
                 "SOURCE_LABEL", "LEDGER_TAB", "RATES_TAB"):
        monkeypatch.setenv(name, "x")
    monkeypatch.setenv("ACCOUNT_MAP", json.dumps({"1111": {"USD": "A"}}))
    for name in ("NOTICE_SENDERS", "STATEMENT_SENDERS"):
        monkeypatch.setenv(name, '["Avisos@bank.example"]')
    monkeypatch.setenv("NOTICE_SUBJECTS", json.dumps(SUBJECTS))
    monkeypatch.setenv("STATEMENT_SUBJECTS", '["Estado"]')
    monkeypatch.setenv("START_DATE", "2026-12-01")
    monkeypatch.delenv("DRY_RUN", raising=False)
    assert Config.from_env().dry_run
    assert Config.from_env().notice_senders == ("avisos@bank.example",)
    monkeypatch.setenv("DRY_RUN", "0")
    assert not Config.from_env().dry_run
