"""All data here is invented; only the layout follows the real emails."""

from datetime import date, datetime
from decimal import Decimal

import pytest

from ledger_sync.model import ParseError
from ledger_sync.config import NOTICE_KINDS
from ledger_sync.notices import PARSERS
from ledger_sync.notices import parse as parse_with


SUBJECTS = {
    "purchase": "Aviso de compra*",
    "payment": "Aviso de pago",
    "transfer": "Transferencia",
    "sinpe_movil": "Aviso SINPE Movil",
    "sinpe": "Aviso SINPE Banco*",
}


def parse(subject, html):
    return parse_with(subject, html, SUBJECTS)


def table(*pairs):
    rows = "".join(f"<tr><td>{a}</td><td>{b}</td></tr>" for a, b in pairs)
    return f"<html><style>p{{}}</style><title>x</title><table>{rows}</table></html>"


def purchase(kind="COMPRA", card="MASTER", amount="CRC 5,080.00"):
    return table(
        ("Comercio:", "TIENDA PRUEBA 01"), ("Ciudad y pa&iacute;s:", "SAN JOSE, Costa Rica"),
        ("Fecha:", "Dic 29, 2026, 22:29"), (f"{card}:", "************1111"),
        ("Autorizaci&oacute;n:", "123456"), ("Referencia:", "99887766"),
        ("Tipo de Transacci&oacute;n:", kind), ("Monto:", amount),
    )  # fmt: skip


SUBJECT = "Aviso de compra TIENDA PRUEBA 01 29-12-2026 - 22:29"


def test_purchase():
    m = parse(SUBJECT, purchase())
    assert (m.ending, m.currency, m.debit) == ("1111", "CRC", Decimal("5080.00"))
    assert m.description == "TIENDA PRUEBA 01"
    assert m.at == datetime(2026, 12, 29, 22, 29)
    assert m.reference == "123456"


def test_purchase_in_dollars_on_another_brand():
    m = parse(SUBJECT, purchase(card="AMERICAN EXPRESS", amount="USD 12.34"))
    assert (m.currency, m.debit) == ("USD", Decimal("12.34"))


def test_unknown_transaction_type_is_reported_not_guessed():
    with pytest.raises(ParseError):
        parse(SUBJECT, purchase(kind="REVERSION"))


def test_changed_layout_is_reported():
    with pytest.raises(ParseError):
        parse(SUBJECT, "<p>Otra cosa</p>")


def test_service_payment():
    html = "<p>Se ha realizado un pago de servicio de Internet Hogar desde Banca Móvil .</p>" + table(
        ("Alias:", "CASA"), ("N&uacute;mero de contrato:", "555"),
        ("Fecha de Pago:", "2026-12-14 10:04:47.025"),
        ("N&uacute;mero de Autorizaci&oacute;n:", "900000001"),
        ("Forma de Pago:", "******************2222"), ("Monto:", "62,170.51 CRC"),
        ("Periodo:", "202612"), ("Monto:", "62170.51"),
    )  # fmt: skip
    m = parse("Aviso de pago", html)
    assert (m.ending, m.currency, m.debit) == ("2222", "CRC", Decimal("62170.51"))
    assert m.description == "Pago Internet Hogar 555"
    assert (m.day, m.reference) == (date(2026, 12, 14), "900000001")


def test_transfer_with_dropped_zero():
    html = "<p>por un monto de 206.9 USD.</p>" + table(
        ("Cuenta origen", "CR****************2222"), ("Tipo de movimiento", "D&eacute;bito"),
        ("Monto", "206.9 USD."), ("Fecha", "30/12/2026 a las 21:5:0"),
        ("N&uacute;mero de referencia", "966000001"),
    )  # fmt: skip
    m = parse("Transferencia", html)
    assert (m.debit, m.credit) == (Decimal("206.9"), 0)
    assert m.at == datetime(2026, 12, 30, 21, 5)
    assert m.reference == "966000001"


def test_sinpe_movil_sent():
    html = (
        "<p>El banco le comunica que realiz&oacute; una transferencia SINPE M&oacute;vil desde su cuenta: "
        "CR9201XXXXXXXXXXXX2222 al tel&eacute;fono 8******0 por un monto de 90,000.00 Colones con el "
        "n&uacute;mero de referencia 2026123010284000700000001 por concepto de  Pan_y_leche, la cual "
        "se aplic&oacute;  correctamente el 30/12/2026 a las 21:04.</p>"
    )
    m = parse("Aviso SINPE Móvil", html)
    assert (m.ending, m.currency, m.debit) == ("2222", "CRC", Decimal("90000.00"))
    assert m.description == "SINPE MOVIL Pan y leche"


def test_sinpe_movil_received_waits_for_the_statement():
    html = "<p>El banco le comunica que recibi&oacute; una transferencia SINPE MOVIL con el ...</p>"
    assert parse("Aviso SINPE Móvil", html) is None


SINPE = "Aviso SINPE Banco de Prueba"


def test_sinpe_sent():
    html = (
        "<p>la transferencia SINPE en tiempo real con el número de referencia 2026123010222010500000001 "
        "se aplicó en la cuenta destino CR7401XXXXXXXXXXXX9999 el 30/12/2026 a las 9:03 PM, debitando su "
        "cuenta IBAN CR9201XXXXXXXXXXXX2222 un monto de 1,000.00 Dólares por concepto de Pago_mensual. "
        "Muchas gracias.</p>"
    )
    m = parse(SINPE, html)
    assert (m.ending, m.debit, m.credit) == ("2222", Decimal("1000.00"), 0)
    assert m.at == datetime(2026, 12, 30, 21, 3)
    assert m.description == "SINPE A: Pago mensual"


def test_sinpe_received_just_after_midnight():
    html = (
        "<p>El banco le comunica que recibió una transferencia SINPE con el número de referencia "
        "2026121890122010000000001 a su cuenta IBAN CR9201XXXXXXXXXXXX2222 por un monto de 2,000.50 "
        "Dólares por concepto 123 Empresa Inc, la cual se aplicó correctamente el día 18/12/2026 a las "
        "12:11 AM. Muchas gracias.</p>"
    )
    m = parse(SINPE, html)
    assert (m.debit, m.credit) == (0, Decimal("2000.50"))
    assert m.at == datetime(2026, 12, 18, 0, 11)


@pytest.mark.parametrize("subject", ["Otro aviso", "Aviso de pago pendiente", "Transferencia programada"])
def test_other_emails_are_ignored(subject):
    assert parse(subject, "<p>hola</p>") is None


def test_every_configurable_kind_has_a_parser():
    assert set(PARSERS) == NOTICE_KINDS == set(SUBJECTS)
