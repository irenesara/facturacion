"""Pestaña y diálogo de gestión del catálogo de Productos y Servicios."""

import tkinter as tk
from tkinter import ttk, messagebox
from decimal import Decimal
from typing import Optional, Callable

from app.models import Producto
from app.db import get_productos, get_producto, save_producto, toggle_producto_activo
from app.calculos import formato_moneda, redondear


class DialogoProducto(tk.Toplevel):
    def __init__(
        self,
        parent,
        conn,
        producto: Optional[Producto] = None,
        on_guardado: Optional[Callable[[], None]] = None,
    ):
        super().__init__(parent)
        self.conn = conn
        self.producto = producto
        self.on_guardado = on_guardado

        self.title("Editar producto/servicio" if producto else "Nuevo producto/servicio")
        self.geometry("450x260")
        self.resizable(False, False)
        self.transient(parent)
        self.grab_set()

        self._crear_widgets()
        if self.producto:
            self._cargar_datos()

        self.ent_desc.focus_set()

    def _crear_widgets(self):
        contenedor = ttk.Frame(self, padding="16 16 16 16")
        contenedor.pack(fill=tk.BOTH, expand=True)

        self.var_desc = tk.StringVar()
        self.var_precio = tk.StringVar(value="0,00")
        self.var_iva = tk.StringVar(value="21")
        self.var_activo = tk.BooleanVar(value=True)

        frame_form = ttk.LabelFrame(contenedor, text=" Datos del concepto ", padding="12 10 12 10")
        frame_form.pack(fill=tk.BOTH, expand=True)

        # Descripción
        lbl_desc = ttk.Label(frame_form, text="Descripción (*):")
        lbl_desc.grid(row=0, column=0, sticky=tk.W, pady=4)
        self.ent_desc = ttk.Entry(frame_form, textvariable=self.var_desc, width=32)
        self.ent_desc.grid(row=0, column=1, sticky=tk.W, pady=4, padx=(8, 0))

        # Precio
        lbl_precio = ttk.Label(frame_form, text="Precio base (€):")
        lbl_precio.grid(row=1, column=0, sticky=tk.W, pady=4)
        ent_precio = ttk.Entry(frame_form, textvariable=self.var_precio, width=15)
        ent_precio.grid(row=1, column=1, sticky=tk.W, pady=4, padx=(8, 0))

        # Tipo de IVA
        lbl_iva = ttk.Label(frame_form, text="Tipo de IVA (%):")
        lbl_iva.grid(row=2, column=0, sticky=tk.W, pady=4)
        cb_iva = ttk.Combobox(
            frame_form,
            textvariable=self.var_iva,
            values=["21", "10", "4", "0"],
            width=12,
            state="readonly",
        )
        cb_iva.grid(row=2, column=1, sticky=tk.W, pady=4, padx=(8, 0))

        # Activo
        chk_activo = ttk.Checkbutton(
            frame_form,
            text="Producto activo (disponible en facturas)",
            variable=self.var_activo,
        )
        chk_activo.grid(row=3, column=0, columnspan=2, sticky=tk.W, pady=(8, 0))

        # Botones
        frame_botones = ttk.Frame(contenedor)
        frame_botones.pack(fill=tk.X, pady=(12, 0))

        btn_guardar = ttk.Button(frame_botones, text="Guardar producto", command=self._guardar)
        btn_guardar.pack(side=tk.RIGHT, padx=(8, 0))

        btn_cancelar = ttk.Button(frame_botones, text="Cancelar", command=self.destroy)
        btn_cancelar.pack(side=tk.RIGHT)

    def _cargar_datos(self):
        if not self.producto:
            return
        self.var_desc.set(self.producto.descripcion)
        # Mostrar con coma decimal
        self.var_precio.set(f"{self.producto.precio:.2f}".replace(".", ","))
        self.var_iva.set(str(int(self.producto.tipo_iva) if self.producto.tipo_iva % 1 == 0 else self.producto.tipo_iva))
        self.var_activo.set(bool(self.producto.activo))

    def _guardar(self):
        desc = self.var_desc.get().strip()
        if not desc:
            messagebox.showerror("Campo obligatorio", "La descripción es obligatoria.", parent=self)
            self.ent_desc.focus_set()
            return

        try:
            precio_str = self.var_precio.get().replace(",", ".").strip()
            precio_dec = Decimal(precio_str)
            if precio_dec < Decimal("0"):
                raise ValueError("El precio no puede ser negativo.")
        except Exception:
            messagebox.showerror("Precio inválido", "Por favor introduzca un precio numérico válido (mayor o igual a 0).", parent=self)
            return

        try:
            iva_str = self.var_iva.get().replace(",", ".").strip()
            iva_dec = Decimal(iva_str)
        except Exception:
            iva_dec = Decimal("21")

        prod = Producto(
            id=self.producto.id if self.producto else None,
            descripcion=desc,
            precio=redondear(precio_dec),
            tipo_iva=redondear(iva_dec),
            activo=1 if self.var_activo.get() else 0,
        )

        try:
            save_producto(self.conn, prod)
            if self.on_guardado:
                self.on_guardado()
            self.destroy()
        except Exception as e:
            messagebox.showerror("Error", f"No se pudo guardar el producto:\n{e}", parent=self)


class PestanaProductos(ttk.Frame):
    def __init__(self, parent, conn):
        super().__init__(parent, padding="12 12 12 12")
        self.conn = conn

        self._crear_widgets()
        self.recargar()

    def _crear_widgets(self):
        frame_top = ttk.Frame(self)
        frame_top.pack(fill=tk.X, pady=(0, 10))

        self.var_solo_activos = tk.BooleanVar(value=False)
        chk_activos = ttk.Checkbutton(
            frame_top,
            text="Mostrar solo productos activos",
            variable=self.var_solo_activos,
            command=self.recargar,
        )
        chk_activos.pack(side=tk.LEFT)

        btn_nuevo = ttk.Button(frame_top, text="+ Nuevo concepto", command=self._nuevo_producto)
        btn_nuevo.pack(side=tk.RIGHT)

        btn_toggle = ttk.Button(
            frame_top, text="Activar / Desactivar", command=self._toggle_activo
        )
        btn_toggle.pack(side=tk.RIGHT, padx=6)

        btn_editar = ttk.Button(frame_top, text="Editar", command=self._editar_producto)
        btn_editar.pack(side=tk.RIGHT, padx=6)

        # Treeview de Conceptos
        columnas = ("descripcion", "precio", "tipo_iva", "veces_usado", "ultimo_uso", "activo")
        self.tree = ttk.Treeview(self, columns=columnas, show="headings", selectmode="browse")

        self.tree.heading("descripcion", text="Concepto")
        self.tree.heading("precio", text="Último precio")
        self.tree.heading("tipo_iva", text="IVA")
        self.tree.heading("veces_usado", text="Veces usado")
        self.tree.heading("ultimo_uso", text="Último uso")
        self.tree.heading("activo", text="Activo")

        self.tree.column("descripcion", width=280, anchor=tk.W)
        self.tree.column("precio", width=105, anchor=tk.E)
        self.tree.column("tipo_iva", width=80, anchor=tk.CENTER)
        self.tree.column("veces_usado", width=90, anchor=tk.CENTER)
        self.tree.column("ultimo_uso", width=95, anchor=tk.CENTER)
        self.tree.column("activo", width=75, anchor=tk.CENTER)

        scrollbar = ttk.Scrollbar(self, orient=tk.VERTICAL, command=self.tree.yview)
        self.tree.configure(yscrollcommand=scrollbar.set)

        self.tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        scrollbar.pack(side=tk.RIGHT, fill=tk.Y)

        self.tree.bind("<Double-1>", lambda _: self._editar_producto())

    def recargar(self):
        solo_act = self.var_solo_activos.get()
        productos = get_productos(self.conn, solo_activos=solo_act)

        for item in self.tree.get_children():
            self.tree.delete(item)

        for p in productos:
            activo_txt = "Sí" if p.activo == 1 else "No"
            self.tree.insert(
                "",
                tk.END,
                iid=str(p.id),
                values=(
                    p.descripcion,
                    formato_moneda(p.precio),
                    f"{p.tipo_iva} %",
                    p.veces_usado,
                    p.ultimo_uso or "-",
                    activo_txt,
                ),
            )

    def _obtener_producto_seleccionado(self) -> Optional[Producto]:
        seleccion = self.tree.selection()
        if not seleccion:
            messagebox.showinfo("Selección", "Por favor, seleccione un producto de la lista.", parent=self)
            return None
        prod_id = int(seleccion[0])
        return get_producto(self.conn, prod_id)

    def _nuevo_producto(self):
        DialogoProducto(self, self.conn, producto=None, on_guardado=self.recargar)

    def _editar_producto(self):
        producto = self._obtener_producto_seleccionado()
        if producto:
            DialogoProducto(self, self.conn, producto=producto, on_guardado=self.recargar)

    def _toggle_activo(self):
        producto = self._obtener_producto_seleccionado()
        if not producto:
            return
        toggle_producto_activo(self.conn, producto.id)
        self.recargar()

