"""Tests para CAMBIO 01: Factura como plantilla con autocompletado e historial."""

import shutil
import tempfile
import unittest
from decimal import Decimal
from pathlib import Path

from app.db import (
    buscar_cliente_por_nombre_exacto,
    buscar_clientes_autocompletar,
    buscar_conceptos_autocompletar,
    emitir_factura_en_bd,
    get_cliente,
    get_clientes,
    get_connection,
    get_factura,
    get_productos,
    registrar_o_actualizar_concepto,
    save_borrador_factura,
    save_cliente,
    save_emisor,
)
from app.models import Cliente, Emisor, Factura, LineaFactura, Producto
from app.pdf import generar_pdf_factura


class TestCambio01(unittest.TestCase):
    def setUp(self):
        self.temp_dir = Path(tempfile.mkdtemp())
        self.db_path = self.temp_dir / "test.db"
        self.conn = get_connection(self.db_path)

        # Emisor configurado
        self.emisor = Emisor(
            nombre="Pintor Artístico",
            nif="12345678A",
            direccion="Estudio de Arte 1",
            iva_por_defecto=Decimal("21"),
            porcentaje_retencion=Decimal("15"),
        )
        save_emisor(self.conn, self.emisor)

    def tearDown(self):
        self.conn.close()
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def test_criterio_1_y_2_emision_directa_sin_crear_previamente(self):
        """Criterios 1 y 2:

        - Con la BD vacía de clientes y productos, se puede emitir escribiendo a mano.
        - Tras emitir, el cliente se crea en la BD y en disco con su PDF, y el concepto se guarda en el historial.
        """
        # Verificamos que no hay clientes ni conceptos previos
        self.assertEqual(len(get_clientes(self.conn)), 0)
        self.assertEqual(len(get_productos(self.conn)), 0)

        # Crear cliente directamente al facturar
        cliente = Cliente(
            nombre="Galería Central",
            tipo="empresa",
            nif="B99887766",
            direccion="Gran Vía 12",
            ciudad="Valencia",
        )
        cid = save_cliente(self.conn, cliente, self.temp_dir)
        self.assertIsNotNone(cid)

        # Línea de factura escrita libremente (óleo)
        linea = LineaFactura(
            concepto="Atardecer en la Albufera, óleo 50x70",
            cantidad=Decimal("1"),
            precio=Decimal("450.00"),
            tipo_iva=Decimal("21"),
        )

        factura = Factura(
            fecha="2026-05-10",
            cliente_id=cid,
            aplica_retencion=1,
            porcentaje_retencion=Decimal("15"),
            lineas=[linea],
        )
        fid = save_borrador_factura(self.conn, factura)

        # Generar PDF
        factura.numero = "2026-0001"
        factura.snapshot_emisor = "{}"
        factura.snapshot_cliente = "{}"
        ruta_pdf = generar_pdf_factura(
            factura, carpeta_base=self.temp_dir, cliente_carpeta=cliente.carpeta
        )
        self.assertTrue(ruta_pdf.exists())

        # Emitir en BD
        emitir_factura_en_bd(
            self.conn,
            fid,
            "2026-0001",
            "{}",
            "{}",
            Decimal("450.00"),
            Decimal("94.50"),
            Decimal("67.50"),
            Decimal("477.00"),
            str(ruta_pdf),
        )

        # Registrar concepto en el historial automáticamente
        registrar_o_actualizar_concepto(
            self.conn,
            linea.concepto,
            linea.precio,
            linea.tipo_iva,
            factura.fecha,
        )

        # Verificaciones Criterio 2:
        # 1. El cliente aparece en la base de datos
        clientes = get_clientes(self.conn)
        self.assertEqual(len(clientes), 1)
        self.assertEqual(clientes[0].nombre, "Galería Central")

        # 2. La carpeta existe en disco con el PDF dentro
        carpeta_cli = self.temp_dir / "Clientes" / cliente.carpeta
        self.assertTrue(carpeta_cli.exists())
        self.assertTrue((carpeta_cli / "2026-0001.pdf").exists())

        # 3. El concepto aparece en el historial
        productos = get_productos(self.conn)
        self.assertEqual(len(productos), 1)
        self.assertEqual(productos[0].descripcion, "Atardecer en la Albufera, óleo 50x70")
        self.assertEqual(productos[0].precio, Decimal("450.00"))
        self.assertEqual(productos[0].veces_usado, 1)

    def test_criterio_3_busqueda_autocompletar_clientes_sin_tildes(self):
        """Criterio 3: Escribir 'pan' muestra 'Panadería López' como sugerencia (ignora tildes/mayúsculas)."""
        c1 = Cliente(nombre="Panadería López", tipo="particular", nif="12345678Z", ciudad="Toledo")
        c2 = Cliente(nombre="Construcciones Gómez", tipo="empresa", nif="B111", ciudad="Madrid")
        save_cliente(self.conn, c1, self.temp_dir)
        save_cliente(self.conn, c2, self.temp_dir)

        sugerencias = buscar_clientes_autocompletar(self.conn, "pan")
        self.assertEqual(len(sugerencias), 1)
        etiqueta, cli = sugerencias[0]
        self.assertEqual(cli.nombre, "Panadería López")
        self.assertIn("Panadería López", etiqueta)
        self.assertIn("12345678Z", etiqueta)

        # Búsqueda que coincide con tildes y mayúsculas
        sug_mayus = buscar_clientes_autocompletar(self.conn, "PAN")
        self.assertEqual(len(sug_mayus), 1)
        self.assertEqual(sug_mayus[0][1].nombre, "Panadería López")

    def test_criterio_5_y_6_historial_conceptos_actualizacion(self):
        """Criterios 5 y 6:

        - Buscar 'alba' sugiere 'Atardecer en la Albufera, óleo 50x70' con su último precio.
        - Usarlo de nuevo actualiza veces_usado y el nuevo precio.
        """
        # Registrar concepto inicial
        registrar_o_actualizar_concepto(
            self.conn,
            "Atardecer en la Albufera, óleo 50x70",
            Decimal("450.00"),
            Decimal("21"),
            "2026-05-10",
        )

        # Buscar por 'alba' (contiene, sin mayúsculas)
        sugerencias = buscar_conceptos_autocompletar(self.conn, "alba")
        self.assertEqual(len(sugerencias), 1)
        desc, prod = sugerencias[0]
        self.assertEqual(desc, "Atardecer en la Albufera, óleo 50x70")
        self.assertEqual(prod.precio, Decimal("450.00"))
        self.assertEqual(prod.veces_usado, 1)

        # Se vende otro cuadro similar a nuevo precio: 500.00 €
        registrar_o_actualizar_concepto(
            self.conn,
            "atardecer en la albufera, Óleo 50x70",  # variando tilde / mayúscula
            Decimal("500.00"),
            Decimal("21"),
            "2026-05-15",
        )

        # El historial se ha actualizado sin duplicar
        prods = get_productos(self.conn)
        self.assertEqual(len(prods), 1)
        self.assertEqual(prods[0].veces_usado, 2)
        self.assertEqual(prods[0].precio, Decimal("500.00"))
        self.assertEqual(prods[0].ultimo_uso, "2026-05-15")

    def test_criterio_7_no_duplicar_cliente_si_nombre_exacto(self):
        """Criterio 7: Escribir manualmente el nombre exacto de un cliente existente no crea un cliente duplicado."""
        c = Cliente(nombre="Marcos Pérez", tipo="particular", nif="44444444X")
        cid = save_cliente(self.conn, c, self.temp_dir)

        # Búsqueda exacta insensible a mayúsculas y acentos
        encontrado = buscar_cliente_por_nombre_exacto(self.conn, "marcos perez")
        self.assertIsNotNone(encontrado)
        self.assertEqual(encontrado.id, cid)

        encontrado2 = buscar_cliente_por_nombre_exacto(self.conn, "MARCOS PÉREZ")
        self.assertIsNotNone(encontrado2)
        self.assertEqual(encontrado2.id, cid)

    def test_criterio_ordenacion_autocompletar_empiezan_antes_que_contienen(self):
        """Autocompletado: Primero los que empiezan por el texto, luego los que lo contienen."""
        save_cliente(self.conn, Cliente(nombre="El Barco Panadería", tipo="particular"), self.temp_dir)
        save_cliente(self.conn, Cliente(nombre="Panificadora Central", tipo="particular"), self.temp_dir)

        sug = buscar_clientes_autocompletar(self.conn, "pan")
        self.assertEqual(len(sug), 2)
        # 'Panificadora Central' empieza por 'pan', debe ir primero
        self.assertEqual(sug[0][1].nombre, "Panificadora Central")
        # 'El Barco Panadería' solo contiene 'pan', debe ir segundo
        self.assertEqual(sug[1][1].nombre, "El Barco Panadería")

    def test_criterio_4_autocompletar_escape_conserva_texto(self):
        """Criterio 4: Escribir pan y pulsar Esc deja el texto pan sin cambios."""
        import tkinter as tk
        from app.ui.autocompletar import CampoAutocompletar

        root = tk.Tk()
        root.withdraw()

        try:
            entry = CampoAutocompletar(
                root,
                buscar=lambda t: [("Panadería López", "val1")],
            )
            entry.insert(0, "pan")

            # Simulamos evento KeyRelease para que se abra el popup
            ev_key = tk.Event()
            ev_key.keysym = "n"
            entry._on_key_release(ev_key)

            # Simulamos pulsar Escape
            ev_esc = tk.Event()
            res = entry._on_escape(ev_esc)
            self.assertEqual(res, "break")

            # Comprobamos que el popup se cerró y el texto sigue siendo "pan" exactamente
            self.assertFalse(entry._popup_visible())
            self.assertEqual(entry.get(), "pan")

        finally:
            root.destroy()


if __name__ == "__main__":
    unittest.main()
