import unittest
from decimal import Decimal
from app.calculos import (
    redondear,
    calcular_importe_linea,
    calcular_totales,
    formato_moneda,
    formato_fecha,
    parse_fecha,
)
from app.models import LineaFactura


class TestCalculos(unittest.TestCase):
    def test_criterio_4_particular(self):
        """Criterio 4: Factura a un particular: 2 × 100 € al 21 % → base 200,00 €, IVA 42,00 €, sin retención, total 242,00 €."""
        lineas = [
            LineaFactura(
                cantidad=Decimal("2"),
                precio=Decimal("100"),
                descuento=Decimal("0"),
                tipo_iva=Decimal("21"),
            )
        ]
        totales = calcular_totales(lineas, aplica_retencion=False)

        self.assertEqual(totales.base_total, Decimal("200.00"))
        self.assertEqual(totales.iva_total, Decimal("42.00"))
        self.assertEqual(totales.retencion_total, Decimal("0.00"))
        self.assertEqual(totales.total, Decimal("242.00"))
        self.assertEqual(len(totales.desglose_iva), 1)
        self.assertEqual(totales.desglose_iva[0].tipo_iva, Decimal("21"))
        self.assertEqual(totales.desglose_iva[0].base, Decimal("200.00"))
        self.assertEqual(totales.desglose_iva[0].cuota, Decimal("42.00"))

    def test_criterio_5_empresa_retencion_15(self):
        """Criterio 5: Factura a una empresa con retención del 15 %: 1 × 1.000 € al 21 % → base 1.000,00 €, IVA 210,00 €, retención −150,00 €, total 1.060,00 €."""
        lineas = [
            LineaFactura(
                cantidad=Decimal("1"),
                precio=Decimal("1000"),
                descuento=Decimal("0"),
                tipo_iva=Decimal("21"),
            )
        ]
        totales = calcular_totales(
            lineas, aplica_retencion=True, porcentaje_retencion=Decimal("15")
        )

        self.assertEqual(totales.base_total, Decimal("1000.00"))
        self.assertEqual(totales.iva_total, Decimal("210.00"))
        self.assertEqual(totales.retencion_total, Decimal("150.00"))
        self.assertEqual(totales.total, Decimal("1060.00"))

    def test_criterio_6_multiples_ivas(self):
        """Criterio 6: Factura con líneas al 21 % y al 10 % muestra dos bases e IVA separados."""
        lineas = [
            LineaFactura(
                cantidad=Decimal("2"),
                precio=Decimal("50"),
                descuento=Decimal("0"),
                tipo_iva=Decimal("21"),
            ),  # 100.00 base 21%
            LineaFactura(
                cantidad=Decimal("1"),
                precio=Decimal("30"),
                descuento=Decimal("0"),
                tipo_iva=Decimal("10"),
            ),  # 30.00 base 10%
        ]
        totales = calcular_totales(lineas, aplica_retencion=False)

        self.assertEqual(len(totales.desglose_iva), 2)
        # Primer desglose: 21%
        self.assertEqual(totales.desglose_iva[0].tipo_iva, Decimal("21"))
        self.assertEqual(totales.desglose_iva[0].base, Decimal("100.00"))
        self.assertEqual(totales.desglose_iva[0].cuota, Decimal("21.00"))

        # Segundo desglose: 10%
        self.assertEqual(totales.desglose_iva[1].tipo_iva, Decimal("10"))
        self.assertEqual(totales.desglose_iva[1].base, Decimal("30.00"))
        self.assertEqual(totales.desglose_iva[1].cuota, Decimal("3.00"))

        self.assertEqual(totales.base_total, Decimal("130.00"))
        self.assertEqual(totales.iva_total, Decimal("24.00"))
        self.assertEqual(totales.total, Decimal("154.00"))

    def test_descuento_en_linea(self):
        # 10 unidades a 10 € con 10% descuento -> 90.00 €
        imp = calcular_importe_linea(Decimal("10"), Decimal("10"), Decimal("10"))
        self.assertEqual(imp, Decimal("90.00"))

    def test_redondeo_half_up(self):
        # 0.005 -> 0.01
        self.assertEqual(redondear(Decimal("0.005")), Decimal("0.01"))
        # 0.004 -> 0.00
        self.assertEqual(redondear(Decimal("0.004")), Decimal("0.00"))

    def test_formato_moneda(self):
        self.assertEqual(formato_moneda(Decimal("1234.56")), "1.234,56 €")
        self.assertEqual(formato_moneda(Decimal("-150.00")), "-150,00 €")
        self.assertEqual(formato_moneda(Decimal("0")), "0,00 €")
        self.assertEqual(formato_moneda(Decimal("1000000.50")), "1.000.000,50 €")

    def test_formato_y_parse_fecha(self):
        self.assertEqual(parse_fecha("27/10/2026"), "2026-10-27")
        self.assertEqual(parse_fecha("2026-10-27"), "2026-10-27")
        self.assertEqual(formato_fecha("2026-10-27"), "27/10/2026")
        with self.assertRaises(ValueError):
            parse_fecha("fecha_invalida")


if __name__ == "__main__":
    unittest.main()

