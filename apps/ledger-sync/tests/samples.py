"""Invented statements that follow the layout of ``pdftotext -layout``."""


def bank(closing="1,089.71", debits="60.29"):
    return f"""
    CLIENTE DE PRUEBA                                                         02/ENE/27
CUENTA BANCARIA          INVERSIÓN A LA VISTA        CR00 0000 0000 0000 0022 22

Cuenta IBAN: CR00 0000 0000 0000 0022 22
Moneda: U.S. DOLLAR
     TOTAL                MONTO                  TOTAL               MONTO               SALDO PROMEDIO          SALDO ANTERIOR       SALDO A LA FECHA
        3                 {debits}                     1               150.00                   900.00                1,000.00             {closing}
    NO. REFERENCIA                     FECHA            CONCEPTO                              DÉBITOS              CRÉDITOS
         123000000                     DIC/30      TIENDA PRUEBA_ SAN JOSE                      50.00
         123000000                     DIC/30      SUPERMERCADO DE PRUEBASAN JOSE               10.00
    NO. REFERENCIA     FECHA            CONCEPTO              DÉBITOS              CRÉDITOS
         900000002     ENE/01      SINPE MOVIL Pan_y_leche___                       150.00
         900000003     ENE/02      IVA -APP DE PRUEBA             .29
ÚLTIMA LÍNEA                                                   SALDO AL CORTE                    {closing}
Cuenta IBAN: CR00 0000 0000 0000 0033 33
Moneda: COLON COSTARRICENSE
        0                    .00                     0                  .00                    45.00                   45.00                45.00
    NO. REFERENCIA                     FECHA            CONCEPTO                              DÉBITOS              CRÉDITOS
Cuenta IBAN del crédito: CR00 0000 0000 0000 0044 44        Tasa interés total anualizada
"""


def card(purchases="8,000.00"):
    return f"""
Marca de tarjeta: PRUEBA
Número de cuenta: ************5555                                  Para presentar un reclamo
Fecha de corte: 15-ENE-27
                                              Movimientos de la tarjeta de crédito
Saldo Anterior 16-DIC-26                                 40,000.00           5,000.00             0.03-            0.00
 A) Detalle de pago del periodo
                                  ************6666
1217136000001     17-DIC-26       PAGO RECIBIDO...136        40,000.00-          5,000.00-
Total de pagos recibidos                                     40,000.00-          5,000.00-             0.00            0.00
 B) Detalle de compras del periodo
                                  ************6666                        TITULAR
122099300901      18-DIC-26     SUPERMERCADO DE PRUEBA 01               SAN JOSE             CRC                  7,000.00
010268838834      2-ENE-27      PARQUEO                                                      CRC                  1,000.00
Total de compras del periodo (del 16-DIC-26 al 15-ENE-27)                                                         {purchases}       0.00
 C) Detalle de intereses
Monto por intereses corrientes                                                                 100.00                  0.00
Monto por intereses vencidos                                                                 5,000.00                  0.00
Monto por intereses otras líneas de financiamiento                                             400.00                  0.00
Total por concepto de intereses                                                              5,500.00                  0.00
 D) Detalle de otros cargos
111610100300      16-DIC-26     Interes/CXS                                                    USD                                           0.03
Total por concepto otros cargos                                                                                     0.00                0.03
 E) Detalle de productos y servicios de elección voluntaria
121516701699      15-ENE-27    SEGURO DE PRUEBA HOSPITAL               1234                    CRC                 500.00
Total por concepto de productos y servicios de elección voluntaria                                                 500.00               0.00
 F) Cargos por gestión evidenciable de cobro
                  6-ENE-27     COBRANZA ADMINISTRATIVA                                         CRC                 749.99
Total por concepto de cargos por gestión de cobro                                                                  749.99               0.00
 G) Otras notas de crédito
                                          No se registran transacciones en el periodo.
 Saldos al corte por rubro
                                          Otras líneas de financiamiento (Línea # 1)
Moneda                                         CRC                             Tasa nominal anual                 20.00
  15-ENE-27      Pago Recibido No. 2                                                 600.00             0.00         9,000.00
   12-ENE-27     1212101000001 CUOTA:2/60 PRUEBA                   MIENTO (X              1,000.00
"""
