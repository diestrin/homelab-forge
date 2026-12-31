from datetime import date
from decimal import Decimal as D

import pytest
from samples import bank, card

from bac_ledger_sync.model import ParseError
from bac_ledger_sync.statements import parse


def test_bank_accounts_across_new_year_and_pages():
    first, second = parse(bank())
    assert (first.ending, first.period) == ("2222", "2027-01")
    assert [(m.day, m.description, m.debit, m.credit, m.balance) for m in first.movements] == [
        (date(2026, 12, 30), "TIENDA PRUEBA", D("50.00"), 0, D("950.00")),
        (date(2026, 12, 30), "SUPERMERCADO DE PRUEBA", D("10.00"), 0, D("940.00")),
        (date(2027, 1, 1), "SINPE MOVIL Pan y leche", 0, D("150.00"), D("1090.00")),
        (date(2027, 1, 2), "IVA -APP DE PRUEBA", D("0.29"), 0, D("1089.71")),
    ]
    assert first.movements[0].reference == "123000000"
    assert (second.ending, second.movements) == ("3333", [])


@pytest.mark.parametrize("broken", [{"closing": "1,089.70"}, {"debits": "60.30"}])
def test_bank_statement_that_does_not_add_up_is_refused(broken):
    with pytest.raises(ParseError):
        parse(bank(**broken))


def test_card():
    (statement,) = parse(card())
    assert (statement.ending, statement.cutoff) == ("5555", date(2027, 1, 15))
    assert [(m.day, m.currency, m.description, m.debit, m.credit) for m in statement.movements] == [
        (date(2026, 12, 17), "CRC", "PAGO RECIBIDO...136", 0, D("45000.00")),
        (date(2026, 12, 18), "CRC", "SUPERMERCADO DE PRUEBA 01", D("7000.00"), 0),
        (date(2027, 1, 2), "CRC", "PARQUEO", D("1000.00"), 0),
        (date(2026, 12, 16), "USD", "Interes/CXS", D("0.03"), 0),
        (date(2027, 1, 15), "CRC", "SEGURO DE PRUEBA HOSPITAL1234", D("500.00"), 0),
        (date(2027, 1, 6), "CRC", "COBRANZA ADMINISTRATIVA", D("749.99"), 0),
        (date(2027, 1, 12), "CRC", "CUOTA:2/60 PRUEBA MIENTO (X", D("1000.00"), 0),
        # Neither overdue interest nor the part inside the instalment.
        (date(2027, 1, 15), "CRC", "INTERESES CORRIENTES DEL PERIODO", D("100.00"), 0),
    ]


def test_card_section_that_does_not_match_its_total_is_refused():
    with pytest.raises(ParseError):
        parse(card(purchases="8,000.01"))


def test_other_pdfs_are_refused():
    with pytest.raises(ParseError):
        parse("Factura electrónica")
