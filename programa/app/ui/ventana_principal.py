"""Ventana principal de la aplicación con pestañas y menú superior."""

import sys
import tkinter as tk
from tkinter import ttk, messagebox
from pathlib import Path

from app.db import get_connection, get_emisor, is_emisor_completo
from app.config import get_carpeta_base
from app.ui.mis_datos import VentanaMisDatos, obtener_thumbnail
from app.ui.clientes import PestanaClientes, abrir_en_explorador
from app.ui.productos import PestanaProductos
from app.ui.facturas import PestanaFacturas
from app.ui.gastos import PestanaGastos
from app.ui.ingresos import PestanaIngresos
from app.ui.cuentas import PestanaCuentas


class VentanaPrincipal(tk.Tk):
    def __init__(self):
        super().__init__()

        self.geometry("1020x720")
        self.minsize(880, 580)

        # Errores dentro de botones/pestañas: guardarlos y avisar (pythonw no los enseña)
        self.report_callback_exception = self._registrar_error

        # Conexión a la base de datos
        self.conn = get_connection()
        self._banner_thumb_ref = None

        self._configurar_estilos()
        self._crear_menu()
        self._crear_banner_autonoma()
        self._crear_pestanas()
        self._actualizar_titulo()

        # Comprobar primer arranque después de que la ventana se dibuje
        self.after(100, self._verificar_primer_arranque)

    def _registrar_error(self, exc, val, tb):
        import traceback
        from datetime import datetime
        detalle = "".join(traceback.format_exception(exc, val, tb))
        try:
            from app.config import carpeta_config
            ruta = carpeta_config() / "errores.log"
            with open(ruta, "a", encoding="utf-8") as fh:
                fh.write(f"\n===== {datetime.now():%d/%m/%Y %H:%M:%S} =====\n{detalle}")
        except Exception:
            pass
        messagebox.showerror("Error", f"Ha ocurrido un error:\n\n{val}\n\n(Detalle guardado en errores.log)", parent=self)

    def _configurar_estilos(self):
        style = ttk.Style(self)
        try:
            # En Windows usar el tema nativo 'vista' o 'clam'
            if sys.platform == "darwin" and "aqua" in style.theme_names():
                style.theme_use("aqua")
            elif "vista" in style.theme_names():
                style.theme_use("vista")
            elif "clam" in style.theme_names():
                style.theme_use("clam")
        except Exception:
            pass

    def _crear_banner_autonoma(self):
        """Crea una barra superior destacada con los datos de la autónoma y botón directo para editarlos."""
        self.frame_autonoma = ttk.Frame(self, padding="8 8 8 8")
        self.frame_autonoma.pack(fill=tk.X, padx=12, pady=(6, 2))

        frame_izq = ttk.Frame(self.frame_autonoma)
        frame_izq.pack(side=tk.LEFT, fill=tk.Y)

        self.lbl_logo_banner = ttk.Label(frame_izq)
        self.lbl_logo_banner.pack(side=tk.LEFT, padx=(0, 10))

        frame_textos = ttk.Frame(frame_izq)
        frame_textos.pack(side=tk.LEFT, fill=tk.Y)

        self.lbl_nombre_autonoma = ttk.Label(
            frame_textos,
            text="Datos de autónoma",
            font=("Helvetica", 10, "bold"),
            foreground="#1A365D",
        )
        self.lbl_nombre_autonoma.pack(anchor=tk.W)

        self.lbl_detalles_autonoma = ttk.Label(
            frame_textos,
            text="",
            font=("Helvetica", 8),
            foreground="#4A5568",
        )
        self.lbl_detalles_autonoma.pack(anchor=tk.W, pady=(1, 0))

        # Botón directo para modificar datos de la autónoma
        btn_modificar = ttk.Button(
            self.frame_autonoma,
            text="⚙️ Modificar mis datos de autónoma",
            command=self._abrir_mis_datos,
        )
        btn_modificar.pack(side=tk.RIGHT, pady=2)

    def _actualizar_titulo(self, emisor=None):
        if emisor is None:
            emisor = get_emisor(self.conn)

        nombre = emisor.nombre.strip() if emisor and emisor.nombre else ""
        if nombre:
            self.title(f"Facturación — {nombre}")
            self.lbl_nombre_autonoma.config(
                text=f"👤 {emisor.nombre}  (NIF: {emisor.nif})",
                foreground="#1A365D",
            )
            detalles = f"Dirección: {emisor.direccion or 'Sin dirección'}"
            if emisor.iban:
                detalles += f" | IBAN: {emisor.iban}"
            detalles += f" | Retención IRPF: {emisor.porcentaje_retencion}%"
            self.lbl_detalles_autonoma.config(text=detalles)
        else:
            self.title("Facturación")
            self.lbl_nombre_autonoma.config(
                text="⚠️ Datos de autónoma no configurados",
                foreground="#C53030",
            )
            self.lbl_detalles_autonoma.config(
                text="Pulse en 'Modificar mis datos de autónoma' para configurar su NIF, dirección y logotipo."
            )

        # Actualizar miniatura del logo en el banner
        if emisor and emisor.ruta_logo:
            thumb = obtener_thumbnail(emisor.ruta_logo, max_w=80, max_h=38)
            if thumb:
                self._banner_thumb_ref = thumb
                self.lbl_logo_banner.config(image=thumb)
            else:
                self._banner_thumb_ref = None
                self.lbl_logo_banner.config(image="")
        else:
            self._banner_thumb_ref = None
            self.lbl_logo_banner.config(image="")

    def _crear_menu(self):
        barra_menu = tk.Menu(self)

        menu_archivo = tk.Menu(barra_menu, tearoff=0)
        menu_archivo.add_command(label="Mis datos...", command=self._abrir_mis_datos)
        menu_archivo.add_command(
            label="Abrir carpeta de clientes", command=self._abrir_carpeta_clientes
        )
        menu_archivo.add_command(
            label="Abrir carpeta de gastos",
            command=lambda: abrir_en_explorador(get_carpeta_base() / "Gastos"),
        )
        menu_archivo.add_separator()
        menu_archivo.add_command(label="Salir", command=self.destroy)

        barra_menu.add_cascade(label="Archivo", menu=menu_archivo)
        self.config(menu=barra_menu)

    def _crear_pestanas(self):
        self.notebook = ttk.Notebook(self)
        self.notebook.pack(fill=tk.BOTH, expand=True)

        # 1. Clientes
        self.tab_clientes = PestanaClientes(
            self.notebook, self.conn, get_carpeta_base_cb=get_carpeta_base
        )
        self.notebook.add(self.tab_clientes, text="  Clientes  ")

        # 2. Conceptos guardados
        self.tab_productos = PestanaProductos(self.notebook, self.conn)
        self.notebook.add(self.tab_productos, text="  Conceptos guardados  ")

        # 3. Facturas
        self.tab_facturas = PestanaFacturas(
            self.notebook, self.conn, get_carpeta_base_cb=get_carpeta_base
        )
        self.notebook.add(self.tab_facturas, text="  Facturas  ")

        # 4. Ingresos (facturas emitidas + añadidas)
        self.tab_ingresos = PestanaIngresos(
            self.notebook, self.conn, get_carpeta_base_cb=get_carpeta_base
        )
        self.notebook.add(self.tab_ingresos, text="  Ingresos  ")

        # 5. Gastos (facturas recibidas)
        self.tab_gastos = PestanaGastos(
            self.notebook, self.conn, get_carpeta_base_cb=get_carpeta_base
        )
        self.notebook.add(self.tab_gastos, text="  Gastos  ")

        # 5. Cuentas (ingresos y gastos)
        self.tab_cuentas = PestanaCuentas(
            self.notebook, self.conn, get_carpeta_base_cb=get_carpeta_base
        )
        self.notebook.add(self.tab_cuentas, text="  Cuentas  ")

        # Al cambiar de pestaña, recargar los datos
        self.notebook.bind("<<NotebookTabChanged>>", self._on_cambio_pestana)

    def _on_cambio_pestana(self, _=None):
        tab_actual = self.notebook.select()
        if tab_actual == str(self.tab_clientes):
            self.tab_clientes.recargar()
        elif tab_actual == str(self.tab_productos):
            self.tab_productos.recargar()
        elif tab_actual == str(self.tab_facturas):
            self.tab_facturas.recargar()
        elif tab_actual == str(self.tab_ingresos):
            self.tab_ingresos.recargar()
        elif tab_actual == str(self.tab_gastos):
            self.tab_gastos.recargar()
        elif tab_actual == str(self.tab_cuentas):
            self.tab_cuentas.recargar()

    def _verificar_primer_arranque(self):
        if not is_emisor_completo(self.conn):
            self._abrir_mis_datos(es_primer_arranque=True)

    def _abrir_mis_datos(self, es_primer_arranque: bool = False):
        def on_guardar(emisor):
            self._actualizar_titulo(emisor)
            self.tab_facturas.recargar()

        VentanaMisDatos(
            self,
            self.conn,
            es_primer_arranque=es_primer_arranque,
            on_guardar=on_guardar,
        )

    def _abrir_carpeta_clientes(self):
        carpeta_base = get_carpeta_base()
        dir_clientes = carpeta_base / "Clientes"
        dir_clientes.mkdir(parents=True, exist_ok=True)
        abrir_en_explorador(dir_clientes)


def ejecutar_aplicacion():
    app = VentanaPrincipal()
    app.mainloop()


if __name__ == "__main__":
    ejecutar_aplicacion()

