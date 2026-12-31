from dataclasses import replace
from datetime import date, datetime
from decimal import Decimal as D

import pytest

from ledger_sync.ledger import Ledger, UnknownAccount
from ledger_sync.model import Movement
from ledger_sync.statements import Statement

ACCOUNTS = {
    "1111": {"USD": "Cuenta A"},
    "5555": {"USD": "Tarjeta USD", "CRC": "Tarjeta CRC"},
    "9999": None,
}
HEADER = ["Semana", "Fecha"]


def serial(day):
    return (day - date(1899, 12, 30)).days


def old(day, description, debit, category="", note="Est. BANCO 2026-11", account="Cuenta A", ref="1"):
    return ["", serial(day), ref, "", description, debit, 0, 0, 0, account, "USD", category, note, ""]


def ledger(*rows):
    rates = [["Date", "Close"], [serial(date(2026, 12, 1)), 500]]
    return Ledger.load([HEADER, *rows], rates, ACCOUNTS, "BANCO")


def notice(message_id="a1", **changes):
    base = Movement(
        ending="1111", currency="CRC", day=date(2026, 12, 10), at=datetime(2026, 12, 10, 9, 0),
        description="TIENDA PRUEBA 01", debit=D("5000"), reference="77", kind="purchase",
        message_id=message_id,
    )  # fmt: skip
    return replace(base, **changes)


def posted(**changes):
    base = Movement(
        ending="1111", currency="USD", day=date(2026, 12, 11), description="TIENDA PRUEBA",
        debit=D("10.20"), reference="121100000", balance=D("89.80"),
    )  # fmt: skip
    return replace(base, **changes)


def december(*movements, ending="1111"):
    return Statement(ending, date(2026, 12, 31), list(movements))


def test_notice_becomes_a_provisional_row_in_the_account_currency():
    book = ledger(old(date(2026, 11, 3), "TIENDA PRUEBA", 8, "Comida"))
    book.add_notice(notice())
    (row,) = book.new
    assert (row.account, row.currency, row.debit) == ("Cuenta A", "USD", D("10.00"))
    assert row.category == "Comida"
    assert row.note == "Provisional BANCO 2026-12-10 09:00 [correo a1]"


def test_reading_the_same_email_twice_adds_nothing():
    book = ledger()
    book.add_notice(notice())
    book.add_notice(notice())
    assert len(book.new) == 1


def test_two_equal_purchases_are_two_rows():
    book = ledger()
    book.add_notice(notice("a1"))
    book.add_notice(notice("a2"))
    assert len(book.new) == 2


def test_mixed_history_leaves_the_category_empty():
    day = date(2026, 11, 3)
    book = ledger(old(day, "TIENDA PRUEBA", 8, "Comida"), old(day, "TIENDA PRUEBA", 9, "Casa"))
    book.add_notice(notice())
    assert book.new[0].category == ""


def test_internal_transfer_keeps_its_note():
    note = "Est. BANCO 2026-11. Movimiento interno entre cuentas"
    book = ledger(old(date(2026, 11, 3), "TEF A : 000000001", 100, note=note))
    book.add_statement(december(posted(description="TEF A : 000000001")))
    assert book.new[0].note == "Est. BANCO 2026-12. Movimiento interno entre cuentas"


def test_statement_confirms_the_provisional_row_and_keeps_the_category():
    book = ledger()
    book.add_notice(notice())
    book.new[0].category = "Elegida a mano"
    book.add_statement(december(posted()))
    (row,) = book.new
    assert (row.day, row.debit, row.balance) == (date(2026, 12, 11), D("10.20"), D("89.80"))
    assert row.category == "Elegida a mano"
    assert row.note == "Est. BANCO 2026-12 [correo a1]"
    # The email is still inside the lookback window on the next run.
    book.add_notice(notice())
    assert len(book.new) == 1


def test_statement_twice_adds_nothing():
    book = ledger()
    twice = december(posted(), posted())
    book.add_statement(twice)
    assert len(book.new) == 2
    book.add_statement(twice)
    assert len(book.new) == 2


def test_late_email_does_not_duplicate_a_loaded_statement():
    book = ledger(old(date(2026, 12, 11), "TIENDA PRUEBA", 10.2))
    book.add_notice(notice())
    assert not book.new
    assert book.changed()[0].mail_ids == ["a1"]


def test_unposted_notice_is_flagged_once_and_never_deleted():
    book = ledger()
    book.add_notice(notice())
    other = december(posted(description="OTRA TIENDA", debit=D("3")))
    book.add_statement(other)
    book.add_statement(other)
    flagged = [r for r in book.new if "Revisar" in r.note]
    assert len(flagged) == 1
    assert flagged[0].note.count("Revisar") == 1


def test_notice_near_the_cutoff_waits_for_the_next_statement():
    book = ledger()
    book.add_notice(notice(day=date(2026, 12, 30), at=datetime(2026, 12, 30, 9, 0)))
    book.add_statement(december(posted(description="OTRA TIENDA", debit=D("3"))))
    assert not any("Revisar" in r.note for r in book.new)


@pytest.mark.parametrize("order", [(0, 1), (1, 0)])
def test_both_emails_of_one_sinpe_movil_are_one_row(order):
    sinpe = notice("a1", kind="sinpe_movil", description="SINPE MOVIL Pan", reference="2026")
    exact = notice(
        "a2", kind="transfer", description="Transferencia", currency="USD", debit=D("10.21"),
        reference="966000001", at=datetime(2026, 12, 10, 9, 1),
    )  # fmt: skip
    book = ledger()
    for i in order:
        book.add_notice((sinpe, exact)[i])
    (row,) = book.new
    assert (row.debit, row.reference) == (D("10.21"), "966000001")
    assert row.description == "SINPE MOVIL Pan"
    assert sorted(row.mail_ids) == ["a1", "a2"]


def test_card_currency_chooses_the_row_account():
    book = ledger()
    book.add_notice(notice(ending="5555"))
    assert (book.new[0].account, book.new[0].debit, book.new[0].rate) == ("Tarjeta CRC", 5000, 500)


def test_ignored_and_unknown_accounts():
    book = ledger()
    book.add_notice(notice(ending="9999"))
    book.add_statement(december(posted(), ending="9999"))
    assert not book.new
    with pytest.raises(UnknownAccount):
        book.add_notice(notice(ending="0000"))
    with pytest.raises(UnknownAccount):
        book.add_statement(december(posted(), ending="0000"))
    assert not book.new


def test_cells_cannot_run_as_formulas_and_keep_zeros():
    book = ledger(old(date(2026, 11, 3), "X", 1))
    book.add_notice(notice(description="=IMPORTDATA(1)", reference="0077"))
    book.number_new_rows()
    cells = book.new[0].cells()
    assert (cells[2], cells[4]) == ("'0077", "'=IMPORTDATA(1)")
    assert cells[0] == "=CONCAT(YEAR(B3), WEEKNUM(B3))"
    assert cells[1] == "2026-12-10"
