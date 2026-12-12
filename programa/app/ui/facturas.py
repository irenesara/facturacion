"""Pestaña de gestión de Facturas, resumen trimestral y editor de facturas tipo plantilla."""

import json
from datetime import datetime
from decimal import Decimal
from pathlib import Path
from typing import Optional, List, Callable, Dict, Any
import tkinter as tk
from tkinter import ttk, messagebox, simpledialog

from app.models import Factura, LineaFactura, Cliente, Emisor, Producto
from app.db import (
    get_facturas,
    get_factura,
    save_borrador_factura,
    delete_factura_borrador,
    emitir_factura_en_bd,
    marcar_factura_cobrada,
    desmarcar_factura_cobrada,
    get_clientes,
    get_cliente,
    get_emisor,
    is_emisor_completo,
    get_resumen_trimestre,
    buscar_clientes_autocompletar,
    buscar_cliente_por_nombre_exacto,
    buscar_conceptos_autocompletar,
    registrar_o_actualizar_concepto,
    save_cliente,
)
from app.calculos import (
    calcular_totales,
    calcular_importe_linea,
    formato_moneda,
    formato_fecha,
    parse_fecha,
    redondear,
)
from app.numeracion import (
    sugerir_siguiente_numero,
    validar_numero_manual,
    ultima_factura_posterior,
)
from app.pdf import generar_pdf_factura
from app.ui.clientes import abrir_en_explorador
from app.ui.autocompletar import CampoAutocompletar
from app.ui.mis_datos import VentanaMisDatos, obtener_thumbnail


class FilaLineaEditable:
    """Representa una fila directamente editable en la plantilla de la factura."""

    def __init__(
        self,
        parent,
        editor: "EditorFactura",
        on_cambio: Callable[[], None],
        on_eliminar: Callable[["FilaLineaEditable"], None],
        on_intro_final: Callable[["FilaLineaEditable"], None],
        buscar_conceptos: Callable[[str], List[Any]],
        iva_por_defecto: Decimal,
        linea_inicial: Optional[LineaFactura] = None,
    ):
        self.editor = editor
        self.on_cambio = on_cambio
        self.on_eliminar = on_eliminar
        self.on_intro_final = on_intro_final

        self.frame = ttk.Frame(parent)
        self.frame.pack(fill=tk.X, pady=2, padx=4)

        self.var_cant = tk.StringVar(value="1")
        self.var_precio = tk.StringVar(value="")
        self.var_dto = tk.StringVar(value="0")
        iva_inicial = int(iva_por_defecto) if iva_por_defecto % 1 == 0 else iva_por_defecto
        self.var_iva = tk.StringVar(value=str(iva_inicial))

        # 1. Concepto con autocompletado
        self.ent_concepto = CampoAutocompletar(
            self.frame,
            buscar=buscar_conceptos,
            al_elegir=self._on_elegir_sugerencia,
            width=36,
        )
        self.ent_concepto.pack(side=tk.LEFT, padx=(0, 4))
        self.ent_concepto.bind("<KeyRelease>", lambda _: self._notificar(), add="+")

        # 2. Cantidad
        self.ent_cant = ttk.Entry(
            self.frame, textvariable=self.var_cant, width=6, justify=tk.RIGHT
        )
        self.ent_cant.pack(side=tk.LEFT, padx=(0, 4))
        self.ent_cant.bind("<KeyRelease>", lambda _: self._notificar())

        # 3. Precio
        self.ent_precio = ttk.Entry(
            self.frame, textvariable=self.var_precio, width=11, justify=tk.RIGHT
        )
        self.ent_precio.pack(side=tk.LEFT, padx=(0, 4))
        self.ent_precio.bind("<KeyRelease>", lambda _: self._notificar())

        # 4. Descuento %
        self.ent_dto = ttk.Entry(
            self.frame, textvariable=self.var_dto, width=6, justify=tk.RIGHT
        )
        self.ent_dto.pack(side=tk.LEFT, padx=(0, 4))
        self.ent_dto.bind("<KeyRelease>", lambda _: self._notificar())
        self.ent_dto.bind("<Return>", lambda _: self.on_intro_final(self))

        # 5. IVA %
        self.cb_iva = ttk.Combobox(
            self.frame,
            textvariable=self.var_iva,
            values=["21", "10", "4", "0"],
            width=5,
            state="readonly",
        )
        self.cb_iva.pack(side=tk.LEFT, padx=(0, 6))
        self.cb_iva.bind("<<ComboboxSelected>>", lambda _: self._notificar())
        self.cb_iva.bind("<Return>", lambda _: self.on_intro_final(self))

        # 6. Importe (Label en tiempo real)
        self.lbl_importe = ttk.Label(
            self.frame, text="", width=13, anchor=tk.E, font=("Helvetica", 9, "bold")
        )
        self.lbl_importe.pack(side=tk.LEFT, padx=(0, 6))

        # 7. Botón eliminar fila [x]
        self.btn_del = ttk.Button(
            self.frame, text="✕", width=3, command=lambda: self.on_eliminar(self)
        )
        self.btn_del.pack(side=tk.LEFT)

        if linea_inicial:
            self._cargar_linea(linea_inicial)
        else:
            self.actualizar_importe()

    def _on_elegir_sugerencia(self, prod: Producto):
        """Al elegir una sugerencia: rellena concepto, IVA y último precio propuesto, seleccionando el precio."""
        self.ent_concepto.delete(0, tk.END)
        self.ent_concepto.insert(0, prod.descripcion)

        iva_str = str(int(prod.tipo_iva) if prod.tipo_iva % 1 == 0 else prod.tipo_iva)
        self.var_iva.set(iva_str)

        precio_str = f"{prod.precio:.2f}".replace(".", ",")
        self.var_precio.set(precio_str)

        # Seleccionar el precio para que el usuario pueda sobrescribirlo directamente
        self.ent_precio.focus_set()
        self.ent_precio.selection_range(0, tk.END)

        self._notificar()

    def _cargar_linea(self, linea: LineaFactura):
        self.ent_concepto.delete(0, tk.END)
        self.ent_concepto.insert(0, linea.concepto)
        self.var_cant.set(str(linea.cantidad))
        self.var_precio.set(f"{linea.precio:.2f}".replace(".", ","))
        self.var_dto.set(str(linea.descuento))
        tipo = int(linea.tipo_iva) if linea.tipo_iva % 1 == 0 else linea.tipo_iva
        self.var_iva.set(str(tipo))
        self.actualizar_importe()

    def _notificar(self):
        self.actualizar_importe()
        self.on_cambio()

    def actualizar_importe(self) -> Optional[Decimal]:
        concepto = self.ent_concepto.get().strip()
        precio_str = self.var_precio.get().replace(",", ".").strip()
        cant_str = self.var_cant.get().replace(",", ".").strip()
        dto_str = self.var_dto.get().replace(",", ".").strip() or "0"

        if not concepto and not precio_str:
            self.lbl_importe.config(text="")
            return None

        try:
            cant = Decimal(cant_str) if cant_str else Decimal("1")
            precio = Decimal(precio_str) if precio_str else Decimal("0.00")
            dto = Decimal(dto_str) if dto_str else Decimal("0")
            if cant <= Decimal("0") or precio < Decimal("0") or not (Decimal("0") <= dto <= Decimal("100")):
                self.lbl_importe.config(text="-")
                return None
            imp = calcular_importe_linea(cant, precio, dto)
            self.lbl_importe.config(text=formato_moneda(imp))
            return imp
        except Exception:
            self.lbl_importe.config(text="-")
            return None

    def es_vacia(self) -> bool:
        return not self.ent_concepto.get().strip() and not self.var_precio.get().strip()

    def a_linea_factura(self, orden: int) -> LineaFactura:
        concepto = self.ent_concepto.get().strip()
        if not concepto:
            raise ValueError(f"La línea {orden + 1} debe tener un concepto.")

        cant_str = self.var_cant.get().replace(",", ".").strip() or "1"
        try:
            cant = Decimal(cant_str)
            if cant <= Decimal("0"):
                raise ValueError()
        except Exception:
            raise ValueError(f"La cantidad en '{concepto}' debe ser mayor que 0.")

        precio_str = self.var_precio.get().replace(",", ".").strip() or "0"
        try:
            precio = Decimal(precio_str)
            if precio < Decimal("0"):
                raise ValueError()
        except Exception:
            raise ValueError(f"El precio en '{concepto}' no puede ser negativo.")

        dto_str = self.var_dto.get().replace(",", ".").strip() or "0"
        try:
            dto = Decimal(dto_str)
            if not (Decimal("0") <= dto <= Decimal("100")):
                raise ValueError()
        except Exception:
            raise ValueError(f"El descuento en '{concepto}' debe estar entre 0% y 100%.")

        iva_str = self.var_iva.get().replace(",", ".").strip() or "21"
        tipo_iva = Decimal(iva_str)
        imp = calcular_importe_linea(cant, precio, dto)

        return LineaFactura(
            orden=orden,
            concepto=concepto,
            cantidad=cant,
            precio=redondear(precio),
            descuento=redondear(dto),
            tipo_iva=redondear(tipo_iva),
            importe=imp,
        )

    def destruir(self):
        self.frame.destroy()


class EditorFactura(tk.Toplevel):
    """Ventana del editor de factura tipo plantilla con autocompletado predictivo."""

    def __init__(
        self,
        parent,
        conn,
        carpeta_base: Path,
        factura_id: Optional[int] = None,
        on_guardado: Optional[Callable[[], None]] = None,
    ):
        super().__init__(parent)
        self.conn = conn
        self.carpeta_base = carpeta_base
        self.factura_id = factura_id
        self.on_guardado = on_guardado

        self.title("Editar factura (Borrador)" if factura_id else "Nueva factura")
        self.geometry("900x740")
        self.minsize(860, 620)
        self.transient(parent)
        self.grab_set()

        self.filas_ui: List[FilaLineaEditable] = []
        self.cliente_cargado: Optional[Cliente] = None

        self._obtener_emisor()
        self._crear_widgets()

        if self.factura_id:
            self._cargar_factura()
        else:
            self._inicializar_nueva()

    def _obtener_emisor(self):
        self.emisor = get_emisor(self.conn)
        self.retencion_emisor = (
            self.emisor.porcentaje_retencion if self.emisor else Decimal("15")
        )
        self.iva_por_defecto = (
            self.emisor.iva_por_defecto if self.emisor else Decimal("21")
        )

    def _crear_widgets(self):
        contenedor = ttk.Frame(self, padding="12 10 12 10")
        contenedor.pack(fill=tk.BOTH, expand=True)

        # -------------------------------------------------------------
        # 1. BLOQUE DE DATOS DEL CLIENTE (Campos editables + Autocompletar)
        # -------------------------------------------------------------
        frame_cliente = ttk.LabelFrame(
            contenedor, text=" Datos del cliente ", padding="10 8 10 8"
        )
        frame_cliente.pack(fill=tk.X, pady=(0, 8))

        # Variables cliente
        self.var_nombre = tk.StringVar()
        self.var_tipo = tk.StringVar(value="particular")
        self.var_nif = tk.StringVar()
        self.var_direccion = tk.StringVar()
        self.var_cp = tk.StringVar()
        self.var_ciudad = tk.StringVar()
        self.var_provincia = tk.StringVar()
        self.var_email = tk.StringVar()
        self.var_telefono = tk.StringVar()

        # Fila 0: Nombre con autocompletado + Tipo + NIF
        ttk.Label(frame_cliente, text="Nombre / Razón Social (*):").grid(
            row=0, column=0, sticky=tk.W, pady=3
        )

        self.ent_nombre = CampoAutocompletar(
            frame_cliente,
            buscar=lambda t: buscar_clientes_autocompletar(self.conn, t),
            al_elegir=self._on_elegir_cliente,
            width=32,
        )
        self.ent_nombre.grid(row=0, column=1, sticky=tk.W, pady=3, padx=(4, 12))

        # Selector Tipo
        frame_tipo = ttk.Frame(frame_cliente)
        frame_tipo.grid(row=0, column=2, columnspan=2, sticky=tk.W, pady=3, padx=(0, 12))
        rb_part = ttk.Radiobutton(
            frame_tipo,
            text="Particular",
            value="particular",
            variable=self.var_tipo,
            command=self._on_tipo_cambiado,
        )
        rb_part.pack(side=tk.LEFT, padx=(0, 8))
        rb_emp = ttk.Radiobutton(
            frame_tipo,
            text="Empresa o autónomo",
            value="empresa",
            variable=self.var_tipo,
            command=self._on_tipo_cambiado,
        )
        rb_emp.pack(side=tk.LEFT)

        self.lbl_nif = ttk.Label(frame_cliente, text="NIF / CIF:")
        self.lbl_nif.grid(row=0, column=4, sticky=tk.W, pady=3)
        ent_nif = ttk.Entry(frame_cliente, textvariable=self.var_nif, width=15)
        ent_nif.grid(row=0, column=5, sticky=tk.W, pady=3, padx=(4, 0))

        # Fila 1: Dirección, CP, Ciudad, Provincia
        ttk.Label(frame_cliente, text="Dirección:").grid(
            row=1, column=0, sticky=tk.W, pady=3
        )
        ent_dir = ttk.Entry(frame_cliente, textvariable=self.var_direccion, width=32)
        ent_dir.grid(row=1, column=1, sticky=tk.W, pady=3, padx=(4, 12))

        ttk.Label(frame_cliente, text="C.P.:").grid(
            row=1, column=2, sticky=tk.W, pady=3
        )
        ent_cp = ttk.Entry(frame_cliente, textvariable=self.var_cp, width=8)
        ent_cp.grid(row=1, column=3, sticky=tk.W, pady=3, padx=(4, 12))

        ttk.Label(frame_cliente, text="Ciudad:").grid(
            row=1, column=4, sticky=tk.W, pady=3
        )
        ent_ciudad = ttk.Entry(frame_cliente, textvariable=self.var_ciudad, width=15)
        ent_ciudad.grid(row=1, column=5, sticky=tk.W, pady=3, padx=(4, 0))

        # Fila 2: Provincia, Email, Teléfono
        ttk.Label(frame_cliente, text="Provincia:").grid(
            row=2, column=0, sticky=tk.W, pady=3
        )
        ent_prov = ttk.Entry(frame_cliente, textvariable=self.var_provincia, width=32)
        ent_prov.grid(row=2, column=1, sticky=tk.W, pady=3, padx=(4, 12))

        ttk.Label(frame_cliente, text="Email:").grid(
            row=2, column=2, sticky=tk.W, pady=3
        )
        ent_email = ttk.Entry(frame_cliente, textvariable=self.var_email, width=22)
        ent_email.grid(row=2, column=3, sticky=tk.W, pady=3, padx=(4, 12))

        ttk.Label(frame_cliente, text="Teléfono:").grid(
            row=2, column=4, sticky=tk.W, pady=3
        )
        ent_tel = ttk.Entry(frame_cliente, textvariable=self.var_telefono, width=15)
        ent_tel.grid(row=2, column=5, sticky=tk.W, pady=3, padx=(4, 0))

        # -------------------------------------------------------------
        # 2. METADATOS DE FACTURA (Fechas y Retención)
        # -------------------------------------------------------------
        frame_meta = ttk.Frame(contenedor)
        frame_meta.pack(fill=tk.X, pady=(0, 6))

        # Nº de factura: se propone el siguiente correlativo, pero se puede cambiar
        ttk.Label(frame_meta, text="Nº factura:").pack(side=tk.LEFT)
        self.var_numero = tk.StringVar()
        self._numero_editado_a_mano = False
        ent_numero = ttk.Entry(frame_meta, textvariable=self.var_numero, width=12)
        ent_numero.pack(side=tk.LEFT, padx=(4, 2))
        ent_numero.bind("<Key>", lambda e: self._marcar_numero_manual())
        btn_sugerir = ttk.Button(
            frame_meta, text="↻", width=3, command=self._restaurar_numero_sugerido
        )
        btn_sugerir.pack(side=tk.LEFT, padx=(0, 16))

        ttk.Label(frame_meta, text="Fecha emisión:").pack(side=tk.LEFT)
        self.var_fecha = tk.StringVar(value=datetime.now().strftime("%d/%m/%Y"))
        ent_fecha = ttk.Entry(frame_meta, textvariable=self.var_fecha, width=12)
        ent_fecha.pack(side=tk.LEFT, padx=(4, 16))
        # Si cambia la fecha (p. ej. de año) se recalcula la sugerencia
        ent_fecha.bind("<FocusOut>", lambda e: self._actualizar_numero_sugerido())

        ttk.Label(frame_meta, text="Vencimiento:").pack(side=tk.LEFT)
        self.var_vencimiento = tk.StringVar()
        ent_venc = ttk.Entry(frame_meta, textvariable=self.var_vencimiento, width=12)
        ent_venc.pack(side=tk.LEFT, padx=(4, 24))

        self.var_aplica_retencion = tk.BooleanVar(value=False)
        self.chk_retencion = ttk.Checkbutton(
            frame_meta,
            text=f"Aplicar retención IRPF ({self.retencion_emisor} %)",
            variable=self.var_aplica_retencion,
            command=self._recalcular_totales_en_vivo,
        )
        self.chk_retencion.pack(side=tk.LEFT)

        # -------------------------------------------------------------
        # 3. LÍNEAS DE FACTURA TIPO PLANTILLA DIRECTA
        # -------------------------------------------------------------
        frame_lineas_contenedor = ttk.LabelFrame(
            contenedor, text=" Conceptos y líneas (escriba directamente) ", padding="8 6 8 6"
        )
        frame_lineas_contenedor.pack(fill=tk.BOTH, expand=True, pady=(0, 8))

        # Cabecera de columnas
        frame_th = ttk.Frame(frame_lineas_contenedor)
        frame_th.pack(fill=tk.X, padx=4, pady=(0, 4))

        ttk.Label(frame_th, text="Concepto", font=("Helvetica", 9, "bold"), width=36).pack(
            side=tk.LEFT, padx=(0, 4)
        )
        ttk.Label(frame_th, text="Cant.", font=("Helvetica", 9, "bold"), width=6, anchor=tk.E).pack(
            side=tk.LEFT, padx=(0, 4)
        )
        ttk.Label(frame_th, text="Precio (€)", font=("Helvetica", 9, "bold"), width=11, anchor=tk.E).pack(
            side=tk.LEFT, padx=(0, 4)
        )
        ttk.Label(frame_th, text="Dto. %", font=("Helvetica", 9, "bold"), width=6, anchor=tk.E).pack(
            side=tk.LEFT, padx=(0, 4)
        )
        ttk.Label(frame_th, text="IVA %", font=("Helvetica", 9, "bold"), width=5, anchor=tk.CENTER).pack(
            side=tk.LEFT, padx=(0, 6)
        )
        ttk.Label(frame_th, text="Importe", font=("Helvetica", 9, "bold"), width=13, anchor=tk.E).pack(
            side=tk.LEFT, padx=(0, 6)
        )

        # Canvas con scroll para las líneas editables
        self.canvas_lineas = tk.Canvas(frame_lineas_contenedor, highlightthickness=0)
        self.sb_lineas = ttk.Scrollbar(
            frame_lineas_contenedor, orient=tk.VERTICAL, command=self.canvas_lineas.yview
        )
        self.frame_filas = ttk.Frame(self.canvas_lineas)

        self.canvas_frame_id = self.canvas_lineas.create_window(
            (0, 0), window=self.frame_filas, anchor=tk.NW
        )
        self.canvas_lineas.configure(yscrollcommand=self.sb_lineas.set)

        self.frame_filas.bind(
            "<Configure>",
            lambda _: self.canvas_lineas.configure(scrollregion=self.canvas_lineas.bbox("all")),
        )
        self.canvas_lineas.bind(
            "<Configure>",
            lambda event: self.canvas_lineas.itemconfig(self.canvas_frame_id, width=event.width),
        )

        self.canvas_lineas.pack(side=tk.TOP, fill=tk.BOTH, expand=True)
        self.sb_lineas.pack(in_=frame_lineas_contenedor, side=tk.RIGHT, fill=tk.Y)

        # Botón para añadir línea
        frame_btn_add = ttk.Frame(frame_lineas_contenedor)
        frame_btn_add.pack(fill=tk.X, pady=(4, 0))
        btn_nueva_fila = ttk.Button(
            frame_btn_add, text="+ Añadir línea", command=self._agregar_fila_vacia
        )
        btn_nueva_fila.pack(side=tk.RIGHT, padx=4)

        # -------------------------------------------------------------
        # 4. NOTAS Y TOTALES EN VIVO
        # -------------------------------------------------------------
        frame_inferior = ttk.Frame(contenedor)
        frame_inferior.pack(fill=tk.X, pady=(0, 8))

        # Notas
        frame_notas = ttk.LabelFrame(
            frame_inferior, text=" Notas / Observaciones ", padding="6 4 6 4"
        )
        frame_notas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=(0, 10))

        self.txt_notas = tk.Text(frame_notas, height=4, width=32, wrap=tk.WORD)
        self.txt_notas.pack(fill=tk.BOTH, expand=True)

        # Totales en vivo
        self.frame_totales = ttk.LabelFrame(
            frame_inferior, text=" Resumen y Totales ", padding="8 6 8 6"
        )
        self.frame_totales.pack(side=tk.RIGHT, fill=tk.Y)

        self.lbl_bases_desglose = ttk.Label(
            self.frame_totales, text="", font=("Helvetica", 8), justify=tk.RIGHT
        )
        self.lbl_bases_desglose.pack(anchor=tk.E, pady=(0, 2))

        self.lbl_total_base = ttk.Label(self.frame_totales, text="Base imponible: 0,00 €")
        self.lbl_total_base.pack(anchor=tk.E)

        self.lbl_total_iva = ttk.Label(self.frame_totales, text="IVA total: 0,00 €")
        self.lbl_total_iva.pack(anchor=tk.E)

        self.lbl_total_retencion = ttk.Label(self.frame_totales, text="Retención IRPF: 0,00 €")
        self.lbl_total_retencion.pack(anchor=tk.E)

        self.lbl_gran_total = ttk.Label(
            self.frame_totales,
            text="TOTAL: 0,00 €",
            font=("Helvetica", 11, "bold"),
            foreground="#1A365D",
        )
        self.lbl_gran_total.pack(anchor=tk.E, pady=(4, 0))

        # -------------------------------------------------------------
        # 5. BOTONES DE ACCIÓN PRINCIPALES
        # -------------------------------------------------------------
        frame_acciones = ttk.Frame(contenedor)
        frame_acciones.pack(fill=tk.X)

        btn_cancelar = ttk.Button(frame_acciones, text="Cancelar", command=self.destroy)
        btn_cancelar.pack(side=tk.RIGHT, padx=(6, 0))

        btn_emitir = ttk.Button(
            frame_acciones, text="Emitir y generar PDF", command=self._emitir_factura
        )
        btn_emitir.pack(side=tk.RIGHT, padx=(6, 0))

        btn_guardar_borrador = ttk.Button(
            frame_acciones, text="Guardar borrador", command=self._guardar_borrador
        )
        btn_guardar_borrador.pack(side=tk.RIGHT)

    def _on_elegir_cliente(self, cliente: Cliente):
        """Al elegir una sugerencia de cliente: rellena los campos y ajusta la retención."""
        self.cliente_cargado = cliente
        self.ent_nombre.delete(0, tk.END)
        self.ent_nombre.insert(0, cliente.nombre)
        self.var_tipo.set(cliente.tipo)
        self.var_nif.set(cliente.nif)
        self.var_direccion.set(cliente.direccion)
        self.var_cp.set(cliente.codigo_postal)
        self.var_ciudad.set(cliente.ciudad)
        self.var_provincia.set(cliente.provincia)
        self.var_email.set(cliente.email)
        self.var_telefono.set(cliente.telefono)

        self._actualizar_etiqueta_nif()
        # Ajustar retención según tipo
        if cliente.tipo == "empresa":
            self.var_aplica_retencion.set(True)
        else:
            self.var_aplica_retencion.set(False)

        self._recalcular_totales_en_vivo()

    def _on_tipo_cambiado(self):
        self._actualizar_etiqueta_nif()
        if self.var_tipo.get() == "empresa":
            self.var_aplica_retencion.set(True)
        else:
            self.var_aplica_retencion.set(False)
        self._recalcular_totales_en_vivo()

    def _actualizar_etiqueta_nif(self):
        if self.var_tipo.get() == "empresa":
            self.lbl_nif.config(text="NIF / CIF (*):")
        else:
            self.lbl_nif.config(text="NIF / CIF:")

    def _marcar_numero_manual(self):
        self._numero_editado_a_mano = True

    def _actualizar_numero_sugerido(self):
        """Rellena el Nº con el siguiente correlativo, salvo que lo haya escrito a mano."""
        if self._numero_editado_a_mano:
            return
        try:
            self.var_numero.set(sugerir_siguiente_numero(self.conn, self.var_fecha.get()))
        except Exception:
            pass

    def _restaurar_numero_sugerido(self):
        self._numero_editado_a_mano = False
        self._actualizar_numero_sugerido()

    def _inicializar_nueva(self):
        self._actualizar_numero_sugerido()
        # La factura nueva empieza con una línea vacía
        self._agregar_fila_vacia()
        self.ent_nombre.focus_set()

    def _cargar_factura(self):
        factura = get_factura(self.conn, self.factura_id)
        if not factura:
            messagebox.showerror("Error", "Factura no encontrada.", parent=self)
            self.destroy()
            return

        if factura.estado != "borrador":
            messagebox.showwarning(
                "Factura no editable",
                f"La factura {factura.numero or factura.id} está {factura.estado} y no se puede modificar.",
                parent=self,
            )
            self.destroy()
            return

        # Cargar datos del cliente
        cli = get_cliente(self.conn, factura.cliente_id)
        if cli:
            self._on_elegir_cliente(cli)

        self.var_fecha.set(formato_fecha(factura.fecha))
        self.var_vencimiento.set(formato_fecha(factura.vencimiento or ""))
        self._actualizar_numero_sugerido()
        self.var_aplica_retencion.set(bool(factura.aplica_retencion))
        self.txt_notas.delete("1.0", tk.END)
        self.txt_notas.insert("1.0", factura.notas or "")

        # Cargar líneas
        for l in factura.lineas:
            self._agregar_fila(linea=l)

        if not self.filas_ui:
            self._agregar_fila_vacia()

        self._recalcular_totales_en_vivo()

    def _agregar_fila(self, linea: Optional[LineaFactura] = None) -> FilaLineaEditable:
        fila = FilaLineaEditable(
            parent=self.frame_filas,
            editor=self,
            on_cambio=self._recalcular_totales_en_vivo,
            on_eliminar=self._eliminar_fila,
            on_intro_final=self._on_intro_en_ultima_fila,
            buscar_conceptos=lambda t: buscar_conceptos_autocompletar(self.conn, t),
            iva_por_defecto=self.iva_por_defecto,
            linea_inicial=linea,
        )
        self.filas_ui.append(fila)
        self._recalcular_totales_en_vivo()
        return fila

    def _agregar_fila_vacia(self):
        nueva = self._agregar_fila()
        nueva.ent_concepto.focus_set()

    def _eliminar_fila(self, fila: FilaLineaEditable):
        if fila in self.filas_ui:
            self.filas_ui.remove(fila)
            fila.destruir()

        # Asegurar al menos una fila vacía
        if not self.filas_ui:
            self._agregar_fila_vacia()
        else:
            self._recalcular_totales_en_vivo()

    def _on_intro_en_ultima_fila(self, fila: FilaLineaEditable):
        """Al pulsar Intro en el último campo de la última fila, añade otra fila."""
        if self.filas_ui and self.filas_ui[-1] == fila:
            self._agregar_fila_vacia()

    def _recalcular_totales_en_vivo(self):
        lineas_validas = []
        for i, f in enumerate(self.filas_ui):
            if not f.es_vacia():
                try:
                    l = f.a_linea_factura(i)
                    lineas_validas.append(l)
                except Exception:
                    pass

        aplica_ret = self.var_aplica_retencion.get()
        totales = calcular_totales(
            lineas_validas,
            aplica_retencion=aplica_ret,
            porcentaje_retencion=self.retencion_emisor,
        )

        desglose_lineas = []
        for d in totales.desglose_iva:
            desglose_lineas.append(
                f"IVA {d.tipo_iva}%: Base {formato_moneda(d.base)} | Cuota {formato_moneda(d.cuota)}"
            )
        self.lbl_bases_desglose.config(text="\n".join(desglose_lineas))

        self.lbl_total_base.config(text=f"Base imponible: {formato_moneda(totales.base_total)}")
        self.lbl_total_iva.config(text=f"IVA total: {formato_moneda(totales.iva_total)}")

        if aplica_ret:
            self.lbl_total_retencion.config(
                text=f"Retención IRPF ({self.retencion_emisor}%): -{formato_moneda(totales.retencion_total)}"
            )
        else:
            self.lbl_total_retencion.config(text="Retención IRPF: no aplica (0,00 €)")

        self.lbl_gran_total.config(text=f"TOTAL A PAGAR: {formato_moneda(totales.total)}")

    def _procesar_cliente(self, preguntar_actualizar: bool = True) -> Cliente:
        """Valida y guarda/actualiza el cliente según las reglas de CAMBIO 01:

        - Si es nuevo, se crea en la BD y en disco.
        - Si existe y se modificaron datos, pregunta si actualizar la ficha.
        - Si coincide con nombre exacto sin mayúsculas/tildes, reutiliza ese cliente.
        """
        nombre = self.ent_nombre.get().strip()
        if not nombre:
            raise ValueError("El nombre del cliente es obligatorio.")

        tipo = self.var_tipo.get()
        nif = self.var_nif.get().strip()
        if tipo == "empresa" and not nif:
            raise ValueError("El NIF es obligatorio para clientes de tipo Empresa.")

        # Buscar si coincide con cliente existente
        cliente_existente = self.cliente_cargado
        if not cliente_existente:
            cliente_existente = buscar_cliente_por_nombre_exacto(self.conn, nombre)

        dir_nueva = self.var_direccion.get().strip()
        cp_nuevo = self.var_cp.get().strip()
        ciudad_nueva = self.var_ciudad.get().strip()
        prov_nueva = self.var_provincia.get().strip()
        email_nuevo = self.var_email.get().strip()
        tel_nuevo = self.var_telefono.get().strip()

        if cliente_existente:
            # Comprobar si hubo cambios respecto a la ficha guardada
            datos_modificados = (
                cliente_existente.direccion.strip() != dir_nueva
                or cliente_existente.codigo_postal.strip() != cp_nuevo
                or cliente_existente.ciudad.strip() != ciudad_nueva
                or cliente_existente.provincia.strip() != prov_nueva
                or cliente_existente.email.strip() != email_nuevo
                or cliente_existente.telefono.strip() != tel_nuevo
                or cliente_existente.nif.strip() != nif
                or cliente_existente.tipo != tipo
                or cliente_existente.nombre.strip() != nombre
            )

            if datos_modificados and preguntar_actualizar:
                actualizar = messagebox.askyesno(
                    "Actualizar ficha",
                    f"Has cambiado los datos de {cliente_existente.nombre}.\n¿Actualizar su ficha de cliente?",
                    parent=self,
                )
                if actualizar:
                    cliente_existente.nombre = nombre
                    cliente_existente.tipo = tipo
                    cliente_existente.nif = nif
                    cliente_existente.direccion = dir_nueva
                    cliente_existente.codigo_postal = cp_nuevo
                    cliente_existente.ciudad = ciudad_nueva
                    cliente_existente.provincia = prov_nueva
                    cliente_existente.email = email_nuevo
                    cliente_existente.telefono = tel_nuevo
                    save_cliente(self.conn, cliente_existente, self.carpeta_base)

            return cliente_existente

        else:
            # Cliente nuevo: crear automáticamente
            nuevo_cli = Cliente(
                nombre=nombre,
                tipo=tipo,
                nif=nif,
                direccion=dir_nueva,
                codigo_postal=cp_nuevo,
                ciudad=ciudad_nueva,
                provincia=prov_nueva,
                email=email_nuevo,
                telefono=tel_nuevo,
            )
            cid = save_cliente(self.conn, nuevo_cli, self.carpeta_base)
            nuevo_cli.id = cid
            self.cliente_cargado = nuevo_cli
            return nuevo_cli

    def _obtener_lineas_factura(self) -> List[LineaFactura]:
        lineas = []
        orden = 0
        for f in self.filas_ui:
            if not f.es_vacia():
                l = f.a_linea_factura(orden)
                lineas.append(l)
                orden += 1

        if not lineas:
            raise ValueError("La factura debe contener al menos una línea con concepto.")
        return lineas

    def _guardar_borrador(self) -> Optional[int]:
        try:
            cliente = self._procesar_cliente(preguntar_actualizar=False)
            lineas = self._obtener_lineas_factura()

            fecha_iso = parse_fecha(self.var_fecha.get())
            venc_str = self.var_vencimiento.get().strip()
            venc_iso = parse_fecha(venc_str) if venc_str else None

            totales = calcular_totales(
                lineas,
                aplica_retencion=self.var_aplica_retencion.get(),
                porcentaje_retencion=self.retencion_emisor,
            )

            factura = Factura(
                id=self.factura_id,
                fecha=fecha_iso,
                vencimiento=venc_iso,
                cliente_id=cliente.id,
                estado="borrador",
                aplica_retencion=1 if self.var_aplica_retencion.get() else 0,
                porcentaje_retencion=self.retencion_emisor,
                notas=self.txt_notas.get("1.0", tk.END).strip(),
                base_total=totales.base_total,
                iva_total=totales.iva_total,
                retencion_total=totales.retencion_total,
                total=totales.total,
                lineas=lineas,
            )

            fid = save_borrador_factura(self.conn, factura)
            messagebox.showinfo(
                "Guardado", "Borrador de factura guardado correctamente.", parent=self
            )
            if self.on_guardado:
                self.on_guardado()
            self.destroy()
            return fid

        except ValueError as ve:
            messagebox.showwarning("Atención", str(ve), parent=self)
            return None
        except Exception as e:
            messagebox.showerror("Error", f"No se pudo guardar el borrador:\n{e}", parent=self)
            return None

    def _emitir_factura(self):
        # 1. Validar emisor obligatorio
        if not is_emisor_completo(self.conn):
            messagebox.showerror(
                "Datos del emisor incompletos",
                "Antes de emitir facturas debe configurar Nombre, NIF y Dirección en 'Mis datos'.",
                parent=self,
            )
            return

        # 2. Validar cliente y líneas
        try:
            cliente = self._procesar_cliente(preguntar_actualizar=True)
            lineas = self._obtener_lineas_factura()
            fecha_iso = parse_fecha(self.var_fecha.get())
            venc_str = self.var_vencimiento.get().strip()
            venc_iso = parse_fecha(venc_str) if venc_str else None
            numero = validar_numero_manual(
                self.conn, self.var_numero.get(), factura_id=self.factura_id
            )
        except ValueError as ve:
            messagebox.showwarning("Atención", str(ve), parent=self)
            return

        # Aviso (no bloqueo) si ya hay facturas de ese año con fecha posterior
        posterior = ultima_factura_posterior(self.conn, fecha_iso)
        if posterior:
            seguir = messagebox.askyesno(
                "Fecha anterior a otra factura",
                f"Ya existe la factura {posterior[0]} con fecha {formato_fecha(posterior[1])}, "
                f"posterior a la de esta ({formato_fecha(fecha_iso)}).\n\n"
                "Normalmente las facturas deben ir en orden de fecha y número. "
                "¿Desea emitirla igualmente?",
                icon="warning",
                parent=self,
            )
            if not seguir:
                return

        # 3. Confirmación de emisión
        confirma = messagebox.askyesno(
            "Confirmar emisión",
            f"Se emitirá la factura nº {numero}.\n"
            "Una vez emitida no podrá modificarse.\n¿Desea emitir la factura y generar el PDF?",
            icon="warning",
            parent=self,
        )
        if not confirma:
            return

        try:
            totales = calcular_totales(
                lineas,
                aplica_retencion=self.var_aplica_retencion.get(),
                porcentaje_retencion=self.retencion_emisor,
            )

            factura = Factura(
                id=self.factura_id,
                fecha=fecha_iso,
                vencimiento=venc_iso,
                cliente_id=cliente.id,
                estado="borrador",
                aplica_retencion=1 if self.var_aplica_retencion.get() else 0,
                porcentaje_retencion=self.retencion_emisor,
                notas=self.txt_notas.get("1.0", tk.END).strip(),
                base_total=totales.base_total,
                iva_total=totales.iva_total,
                retencion_total=totales.retencion_total,
                total=totales.total,
                lineas=lineas,
            )

            # Guardar primero para tener id
            fid = save_borrador_factura(self.conn, factura)
            factura.id = fid

            # Comprobar de nuevo que el número sigue libre (ya con el id del borrador)
            numero = validar_numero_manual(self.conn, numero, factura_id=fid)

            # Congelar snapshots
            emisor = get_emisor(self.conn)
            snap_emisor = json.dumps(
                {
                    "nombre": emisor.nombre,
                    "nif": emisor.nif,
                    "direccion": emisor.direccion,
                    "codigo_postal": emisor.codigo_postal,
                    "ciudad": emisor.ciudad,
                    "provincia": emisor.provincia,
                    "telefono": emisor.telefono,
                    "email": emisor.email,
                    "iban": emisor.iban,
                    "porcentaje_retencion": str(emisor.porcentaje_retencion),
                    "ruta_logo": emisor.ruta_logo,
                }
            )

            # Snapshot del cliente usa exactamente los datos ingresados en pantalla
            snap_cliente = json.dumps(
                {
                    "nombre": self.ent_nombre.get().strip(),
                    "tipo": self.var_tipo.get(),
                    "nif": self.var_nif.get().strip(),
                    "direccion": self.var_direccion.get().strip(),
                    "codigo_postal": self.var_cp.get().strip(),
                    "ciudad": self.var_ciudad.get().strip(),
                    "provincia": self.var_provincia.get().strip(),
                    "email": self.var_email.get().strip(),
                    "telefono": self.var_telefono.get().strip(),
                    "carpeta": cliente.carpeta or cliente.nombre,
                }
            )

            factura.numero = numero
            factura.snapshot_emisor = snap_emisor
            factura.snapshot_cliente = snap_cliente

            # Generar PDF
            ruta_pdf = generar_pdf_factura(
                factura,
                carpeta_base=self.carpeta_base,
                cliente_carpeta=cliente.carpeta or cliente.nombre,
            )

            # Guardar emisión en BD
            emitir_factura_en_bd(
                self.conn,
                factura_id=fid,
                numero=numero,
                snapshot_emisor=snap_emisor,
                snapshot_cliente=snap_cliente,
                base_total=factura.base_total,
                iva_total=factura.iva_total,
                retencion_total=factura.retencion_total,
                total=factura.total,
                ruta_pdf=str(ruta_pdf),
            )

            # Registrar / actualizar conceptos en el historial
            for l in lineas:
                registrar_o_actualizar_concepto(
                    self.conn,
                    descripcion=l.concepto,
                    precio=l.precio,
                    tipo_iva=l.tipo_iva,
                    fecha=factura.fecha,
                )

            messagebox.showinfo(
                "Factura emitida",
                f"Factura {numero} emitida correctamente.\n\nPDF generado en:\n{ruta_pdf}",
                parent=self,
            )

            if self.on_guardado:
                self.on_guardado()

            self.destroy()

            if messagebox.askyesno("Abrir factura", "¿Desea abrir el archivo PDF ahora?"):
                abrir_en_explorador(ruta_pdf)

        except ValueError as ve:
            messagebox.showerror("Error al emitir", str(ve), parent=self)
        except Exception as e:
            messagebox.showerror("Error", f"Ocurrió un error durante la emisión:\n{e}", parent=self)


class PestanaFacturas(ttk.Frame):
    def __init__(self, parent, conn, get_carpeta_base_cb: Callable[[], Path]):
        super().__init__(parent, padding="12 12 12 12")
        self.conn = conn
        self.get_carpeta_base = get_carpeta_base_cb

        self._crear_widgets()
        self.recargar()

    def _crear_widgets(self):
        # 1. Barra de Filtros
        frame_filtros = ttk.LabelFrame(
            self, text=" Filtros de consulta ", padding="10 8 10 8"
        )
        frame_filtros.pack(fill=tk.X, pady=(0, 10))

        # Cliente
        ttk.Label(frame_filtros, text="Cliente:").grid(
            row=0, column=0, sticky=tk.W, padx=(0, 4)
        )
        self.var_filtro_cliente = tk.StringVar(value="Todos")
        self.cb_filtro_cliente = ttk.Combobox(
            frame_filtros,
            textvariable=self.var_filtro_cliente,
            width=22,
            state="readonly",
        )
        self.cb_filtro_cliente.grid(row=0, column=1, sticky=tk.W, padx=(0, 10))
        self.cb_filtro_cliente.bind("<<ComboboxSelected>>", lambda _: self.recargar())

        # Fechas Desde / Hasta
        ttk.Label(frame_filtros, text="Desde:").grid(
            row=0, column=2, sticky=tk.W, padx=(0, 4)
        )
        self.var_desde = tk.StringVar()
        ent_desde = ttk.Entry(
            frame_filtros, textvariable=self.var_desde, width=11
        )
        ent_desde.grid(row=0, column=3, sticky=tk.W, padx=(0, 10))
        ent_desde.bind("<Return>", lambda _: self.recargar())

        ttk.Label(frame_filtros, text="Hasta:").grid(
            row=0, column=4, sticky=tk.W, padx=(0, 4)
        )
        self.var_hasta = tk.StringVar()
        ent_hasta = ttk.Entry(
            frame_filtros, textvariable=self.var_hasta, width=11
        )
        ent_hasta.grid(row=0, column=5, sticky=tk.W, padx=(0, 10))
        ent_hasta.bind("<Return>", lambda _: self.recargar())

        # Estado
        ttk.Label(frame_filtros, text="Estado:").grid(
            row=0, column=6, sticky=tk.W, padx=(0, 4)
        )
        self.var_filtro_estado = tk.StringVar(value="Todos")
        cb_estado = ttk.Combobox(
            frame_filtros,
            textvariable=self.var_filtro_estado,
            values=["Todos", "Borrador", "Emitida", "Cobrada"],
            width=11,
            state="readonly",
        )
        cb_estado.grid(row=0, column=7, sticky=tk.W, padx=(0, 10))
        cb_estado.bind("<<ComboboxSelected>>", lambda _: self.recargar())

        btn_filtrar = ttk.Button(
            frame_filtros, text="Filtrar", command=self.recargar
        )
        btn_filtrar.grid(row=0, column=8, padx=(4, 4))

        btn_limpiar = ttk.Button(
            frame_filtros, text="Limpiar", command=self._limpiar_filtros
        )
        btn_limpiar.grid(row=0, column=9)

        # 2. Barra de Botones de Factura
        frame_btn_fact = ttk.Frame(self)
        frame_btn_fact.pack(fill=tk.X, pady=(0, 8))

        btn_nueva = ttk.Button(
            frame_btn_fact, text="+ Nueva factura", command=self._nueva_factura
        )
        btn_nueva.pack(side=tk.LEFT, padx=(0, 6))

        btn_editar = ttk.Button(
            frame_btn_fact, text="Editar", command=self._editar_factura
        )
        btn_editar.pack(side=tk.LEFT, padx=(0, 6))

        btn_borrar = ttk.Button(
            frame_btn_fact, text="Borrar", command=self._borrar_factura
        )
        btn_borrar.pack(side=tk.LEFT, padx=(0, 12))

        btn_emitir = ttk.Button(
            frame_btn_fact,
            text="Emitir borrador",
            command=self._emitir_borrador_seleccionado,
        )
        btn_emitir.pack(side=tk.LEFT, padx=(0, 6))

        btn_cobro = ttk.Button(
            frame_btn_fact,
            text="Marcar / Desmarcar cobrada",
            command=self._toggle_cobrada,
        )
        btn_cobro.pack(side=tk.LEFT, padx=(0, 6))

        btn_pdf = ttk.Button(
            frame_btn_fact, text="Abrir PDF", command=self._abrir_pdf
        )
        btn_pdf.pack(side=tk.RIGHT)

        # 3. Treeview de Facturas
        columnas = (
            "numero",
            "fecha",
            "cliente",
            "base",
            "iva",
            "retencion",
            "total",
            "estado",
        )
        self.tree = ttk.Treeview(
            self, columns=columnas, show="headings", selectmode="browse"
        )

        self.tree.heading("numero", text="Número")
        self.tree.heading("fecha", text="Fecha")
        self.tree.heading("cliente", text="Cliente")
        self.tree.heading("base", text="Base (€)")
        self.tree.heading("iva", text="IVA (€)")
        self.tree.heading("retencion", text="Retención (€)")
        self.tree.heading("total", text="Total (€)")
        self.tree.heading("estado", text="Estado")

        self.tree.column("numero", width=105, anchor=tk.CENTER)
        self.tree.column("fecha", width=95, anchor=tk.CENTER)
        self.tree.column("cliente", width=220, anchor=tk.W)
        self.tree.column("base", width=95, anchor=tk.E)
        self.tree.column("iva", width=85, anchor=tk.E)
        self.tree.column("retencion", width=95, anchor=tk.E)
        self.tree.column("total", width=105, anchor=tk.E)
        self.tree.column("estado", width=85, anchor=tk.CENTER)

        sb = ttk.Scrollbar(self, orient=tk.VERTICAL, command=self.tree.yview)
        self.tree.configure(yscrollcommand=sb.set)

        self.tree.pack(side=tk.TOP, fill=tk.BOTH, expand=True)
        sb.pack(in_=self, side=tk.RIGHT, fill=tk.Y)

        self.tree.bind("<Double-1>", lambda _: self._on_doble_clic())

        # 4. Pie de la pestaña: Resumen del trimestre seleccionado
        frame_resumen = ttk.LabelFrame(
            self,
            text=" Resumen trimestral (Facturas emitidas y cobradas) ",
            padding="10 8 10 8",
        )
        frame_resumen.pack(fill=tk.X, pady=(10, 0))

        frame_controles_trim = ttk.Frame(frame_resumen)
        frame_controles_trim.pack(side=tk.LEFT, padx=(0, 20))

        ttk.Label(frame_controles_trim, text="Trimestre:").grid(
            row=0, column=0, sticky=tk.W, pady=2
        )
        self.var_trimestre = tk.StringVar(value="T1")
        cb_trim = ttk.Combobox(
            frame_controles_trim,
            textvariable=self.var_trimestre,
            values=[
                "T1 (Ene-Mar)",
                "T2 (Abr-Jun)",
                "T3 (Jul-Sep)",
                "T4 (Oct-Dic)",
            ],
            width=14,
            state="readonly",
        )
        cb_trim.grid(row=0, column=1, sticky=tk.W, padx=(4, 10), pady=2)
        cb_trim.bind(
            "<<ComboboxSelected>>", lambda _: self._actualizar_resumen()
        )

        ttk.Label(frame_controles_trim, text="Año:").grid(
            row=0, column=2, sticky=tk.W, pady=2
        )
        año_actual = datetime.now().year
        self.var_año = tk.StringVar(value=str(año_actual))
        cb_año = ttk.Combobox(
            frame_controles_trim,
            textvariable=self.var_año,
            values=[str(a) for a in range(año_actual - 2, año_actual + 3)],
            width=7,
            state="readonly",
        )
        cb_año.grid(row=0, column=3, sticky=tk.W, padx=(4, 0), pady=2)
        cb_año.bind("<<ComboboxSelected>>", lambda _: self._actualizar_resumen())

        # Etiquetas de resultados del trimestre
        self.frame_datos_resumen = ttk.Frame(frame_resumen)
        self.frame_datos_resumen.pack(side=tk.LEFT, fill=tk.X, expand=True)

        self.lbl_resumen_bases = ttk.Label(
            self.frame_datos_resumen,
            text="Base total: 0,00 € | Retención total: 0,00 € | Total facturado: 0,00 €",
            font=("Helvetica", 9, "bold"),
        )
        self.lbl_resumen_bases.pack(anchor=tk.W)

        self.lbl_resumen_desglose = ttk.Label(
            self.frame_datos_resumen,
            text="IVA Repercutido: Sin datos",
            font=("Helvetica", 9),
            foreground="#4A5568",
        )
        self.lbl_resumen_desglose.pack(anchor=tk.W, pady=(2, 0))

    def _limpiar_filtros(self):
        self.var_filtro_cliente.set("Todos")
        self.var_desde.set("")
        self.var_hasta.set("")
        self.var_filtro_estado.set("Todos")
        self.recargar()

    def recargar(self):
        clientes = get_clientes(self.conn)
        self.clientes_filtro_map = {
            f"{c.nombre} (ID: {c.id})": c.id for c in clientes
        }
        vals_cli = ["Todos"] + list(self.clientes_filtro_map.keys())
        self.cb_filtro_cliente["values"] = vals_cli
        if self.var_filtro_cliente.get() not in vals_cli:
            self.var_filtro_cliente.set("Todos")

        cid = None
        if self.var_filtro_cliente.get() != "Todos":
            cid = self.clientes_filtro_map.get(self.var_filtro_cliente.get())

        desde = self.var_desde.get().strip()
        hasta = self.var_hasta.get().strip()
        estado = self.var_filtro_estado.get().strip()

        try:
            facturas = get_facturas(
                self.conn,
                cliente_id=cid,
                desde_fecha=desde if desde else None,
                hasta_fecha=hasta if hasta else None,
                estado=estado,
            )
        except ValueError as ve:
            messagebox.showwarning("Filtro de fecha inválido", str(ve), parent=self)
            return

        for item in self.tree.get_children():
            self.tree.delete(item)

        for f in facturas:
            num_display = f.numero if f.numero else f"(Borrador #{f.id})"
            ret_display = (
                f"-{formato_moneda(f.retencion_total)}"
                if f.aplica_retencion and f.retencion_total > Decimal("0")
                else "-"
            )
            self.tree.insert(
                "",
                tk.END,
                iid=str(f.id),
                values=(
                    num_display,
                    formato_fecha(f.fecha),
                    f.cliente_nombre or "-",
                    formato_moneda(f.base_total),
                    formato_moneda(f.iva_total),
                    ret_display,
                    formato_moneda(f.total),
                    f.estado.capitalize(),
                ),
            )

        self._actualizar_resumen()

    def _actualizar_resumen(self):
        trim_txt = self.var_trimestre.get()
        trim_num = 1
        if "T1" in trim_txt:
            trim_num = 1
        elif "T2" in trim_txt:
            trim_num = 2
        elif "T3" in trim_txt:
            trim_num = 3
        elif "T4" in trim_txt:
            trim_num = 4

        try:
            año = int(self.var_año.get())
        except Exception:
            año = datetime.now().year

        resumen = get_resumen_trimestre(self.conn, año, trim_num)

        txt_totales = (
            f"Facturas: {resumen['num_facturas']} | "
            f"Base imponible: {formato_moneda(resumen['base_total'])} | "
            f"Retenciones IRPF: {formato_moneda(resumen['retencion_total'])} | "
            f"TOTAL FACTURADO: {formato_moneda(resumen['total'])}"
        )
        self.lbl_resumen_bases.config(text=txt_totales)

        if resumen["desglose_iva"]:
            partes_iva = [
                f"IVA {d['tipo_iva']}%: Cuota {formato_moneda(d['cuota'])} (Base {formato_moneda(d['base'])})"
                for d in resumen["desglose_iva"]
            ]
            self.lbl_resumen_desglose.config(
                text=f"IVA Repercutido ({formato_moneda(resumen['iva_total'])}): "
                + " | ".join(partes_iva)
            )
        else:
            self.lbl_resumen_desglose.config(
                text="IVA Repercutido: 0,00 € (Sin facturación en este trimestre)"
            )

    def _obtener_factura_seleccionada(self) -> Optional[Factura]:
        sel = self.tree.selection()
        if not sel:
            messagebox.showinfo(
                "Selección",
                "Por favor seleccione una factura de la lista.",
                parent=self,
            )
            return None
        fid = int(sel[0])
        return get_factura(self.conn, fid)

    def _on_doble_clic(self):
        factura = self._obtener_factura_seleccionada()
        if not factura:
            return
        if factura.estado == "borrador":
            self._editar_factura()
        else:
            self._abrir_pdf()

    def _nueva_factura(self):
        EditorFactura(
            self,
            self.conn,
            self.get_carpeta_base(),
            factura_id=None,
            on_guardado=self.recargar,
        )

    def _editar_factura(self):
        factura = self._obtener_factura_seleccionada()
        if not factura:
            return
        if factura.estado != "borrador":
            messagebox.showwarning(
                "Factura no editable",
                f"La factura {factura.numero or factura.id} está {factura.estado} y no se puede modificar.",
                parent=self,
            )
            return

        EditorFactura(
            self,
            self.conn,
            self.get_carpeta_base(),
            factura_id=factura.id,
            on_guardado=self.recargar,
        )

    def _borrar_factura(self):
        factura = self._obtener_factura_seleccionada()
        if not factura:
            return
        if factura.estado != "borrador":
            messagebox.showwarning(
                "Factura no borrable",
                f"La factura {factura.numero or factura.id} está {factura.estado} y no se puede borrar.",
                parent=self,
            )
            return

        confirma = messagebox.askyesno(
            "Confirmar borrado",
            f"¿Está seguro de que desea borrar el borrador #{factura.id}?",
            parent=self,
        )
        if not confirma:
            return

        try:
            delete_factura_borrador(self.conn, factura.id)
            self.recargar()
        except Exception as e:
            messagebox.showerror(
                "Error", f"No se pudo borrar la factura:\n{e}", parent=self
            )

    def _emitir_borrador_seleccionado(self):
        factura = self._obtener_factura_seleccionada()
        if not factura:
            return
        if factura.estado != "borrador":
            messagebox.showinfo(
                "Aviso",
                f"La factura seleccionada ya está {factura.estado}.",
                parent=self,
            )
            return

        EditorFactura(
            self,
            self.conn,
            self.get_carpeta_base(),
            factura_id=factura.id,
            on_guardado=self.recargar,
        )

    def _toggle_cobrada(self):
        factura = self._obtener_factura_seleccionada()
        if not factura:
            return

        if factura.estado == "borrador":
            messagebox.showinfo(
                "Borrador",
                "Un borrador no puede marcarse como cobrado. Primero debe emitir la factura.",
                parent=self,
            )
            return

        if factura.estado == "emitida":
            hoy_es = datetime.now().strftime("%d/%m/%Y")
            fecha_input = simpledialog.askstring(
                "Marcar factura como cobrada",
                "Fecha de cobro (dd/mm/aaaa):",
                initialvalue=hoy_es,
                parent=self,
            )
            if not fecha_input:
                return

            try:
                marcar_factura_cobrada(self.conn, factura.id, fecha_input)
                self.recargar()
            except ValueError as ve:
                messagebox.showerror("Fecha inválida", str(ve), parent=self)
            except Exception as e:
                messagebox.showerror(
                    "Error", f"No se pudo marcar como cobrada:\n{e}", parent=self
                )

        elif factura.estado == "cobrada":
            confirma = messagebox.askyesno(
                "Desmarcar cobro",
                f"La factura {factura.numero} está marcada como cobrada el {formato_fecha(factura.fecha_cobro or '')}.\n¿Desea devolverla al estado 'emitida' (pendiente de cobro)?",
                parent=self,
            )
            if confirma:
                desmarcar_factura_cobrada(self.conn, factura.id)
                self.recargar()

    def _abrir_pdf(self):
        factura = self._obtener_factura_seleccionada()
        if not factura:
            return

        if not factura.ruta_pdf:
            messagebox.showinfo(
                "Sin PDF",
                "Esta factura aún no dispone de archivo PDF (es un borrador).",
                parent=self,
            )
            return

        p = Path(factura.ruta_pdf)
        if not p.exists():
            messagebox.showerror(
                "Archivo no encontrado",
                f"No se encontró el archivo PDF en la ruta:\n{p}",
                parent=self,
            )
            return

        abrir_en_explorador(p)
