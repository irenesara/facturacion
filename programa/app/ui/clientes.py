"""Pestaña y diálogo de gestión de Clientes."""

import os
import sys
import subprocess
import tkinter as tk
from tkinter import ttk, messagebox
from pathlib import Path
from typing import Optional, Callable

from app.models import Cliente
from app.db import (
    get_clientes,
    get_cliente,
    save_cliente,
    delete_cliente,
)
from app.config import get_carpeta_base


def abrir_en_explorador(ruta: Path) -> None:
    """Abre un directorio o archivo en el explorador de archivos del sistema."""
    if not ruta.exists():
        ruta.mkdir(parents=True, exist_ok=True)
    try:
        if sys.platform.startswith("win"):
            os.startfile(str(ruta))
        elif sys.platform == "darwin":
            subprocess.run(["open", str(ruta)], check=False)
        else:
            subprocess.run(["xdg-open", str(ruta)], check=False)
    except Exception as e:
        messagebox.showerror("Error", f"No se pudo abrir la carpeta:\n{e}")


class DialogoCliente(tk.Toplevel):
    def __init__(
        self,
        parent,
        conn,
        carpeta_base: Path,
        cliente: Optional[Cliente] = None,
        on_guardado: Optional[Callable[[], None]] = None,
    ):
        super().__init__(parent)
        self.conn = conn
        self.carpeta_base = carpeta_base
        self.cliente = cliente
        self.on_guardado = on_guardado

        self.title("Editar cliente" if cliente else "Nuevo cliente")
        self.geometry("480x430")
        self.resizable(False, False)
        self.transient(parent)
        self.grab_set()

        self._crear_widgets()
        if self.cliente:
            self._cargar_datos()

        self.ent_nombre.focus_set()

    def _crear_widgets(self):
        contenedor = ttk.Frame(self, padding="16 16 16 16")
        contenedor.pack(fill=tk.BOTH, expand=True)

        self.var_tipo = tk.StringVar(value="particular")
        self.var_nombre = tk.StringVar()
        self.var_nif = tk.StringVar()
        self.var_direccion = tk.StringVar()
        self.var_cp = tk.StringVar()
        self.var_ciudad = tk.StringVar()
        self.var_provincia = tk.StringVar()
        self.var_email = tk.StringVar()
        self.var_telefono = tk.StringVar()

        frame_form = ttk.LabelFrame(contenedor, text=" Ficha de cliente ", padding="12 10 12 10")
        frame_form.pack(fill=tk.BOTH, expand=True)

        row = 0

        # Tipo de cliente
        lbl_tipo = ttk.Label(frame_form, text="Tipo de cliente:")
        lbl_tipo.grid(row=row, column=0, sticky=tk.W, pady=4)
        frame_radio = ttk.Frame(frame_form)
        frame_radio.grid(row=row, column=1, sticky=tk.W, pady=4, padx=(8, 0))

        rb1 = ttk.Radiobutton(
            frame_radio,
            text="Particular",
            value="particular",
            variable=self.var_tipo,
            command=self._actualizar_etiqueta_nif,
        )
        rb1.pack(side=tk.LEFT, padx=(0, 10))
        rb2 = ttk.Radiobutton(
            frame_radio,
            text="Empresa o autónomo",
            value="empresa",
            variable=self.var_tipo,
            command=self._actualizar_etiqueta_nif,
        )
        rb2.pack(side=tk.LEFT)
        row += 1

        # Nombre
        lbl_nom = ttk.Label(frame_form, text="Nombre (*):")
        lbl_nom.grid(row=row, column=0, sticky=tk.W, pady=3)
        self.ent_nombre = ttk.Entry(frame_form, textvariable=self.var_nombre, width=35)
        self.ent_nombre.grid(row=row, column=1, sticky=tk.W, pady=3, padx=(8, 0))
        row += 1

        # NIF
        self.lbl_nif = ttk.Label(frame_form, text="NIF / CIF:")
        self.lbl_nif.grid(row=row, column=0, sticky=tk.W, pady=3)
        ent_nif = ttk.Entry(frame_form, textvariable=self.var_nif, width=20)
        ent_nif.grid(row=row, column=1, sticky=tk.W, pady=3, padx=(8, 0))
        row += 1

        def agregar_fila(etiqueta: str, var: tk.StringVar, ancho: int = 35):
            nonlocal row
            lbl = ttk.Label(frame_form, text=f"{etiqueta}:")
            lbl.grid(row=row, column=0, sticky=tk.W, pady=3)
            ent = ttk.Entry(frame_form, textvariable=var, width=ancho)
            ent.grid(row=row, column=1, sticky=tk.W, pady=3, padx=(8, 0))
            row += 1

        agregar_fila("Dirección", self.var_direccion)
        agregar_fila("Código Postal", self.var_cp, ancho=12)
        agregar_fila("Ciudad", self.var_ciudad, ancho=25)
        agregar_fila("Provincia", self.var_provincia, ancho=25)
        agregar_fila("Teléfono", self.var_telefono, ancho=20)
        agregar_fila("Email", self.var_email, ancho=30)

        # Botones
        frame_botones = ttk.Frame(contenedor)
        frame_botones.pack(fill=tk.X, pady=(12, 0))

        btn_guardar = ttk.Button(frame_botones, text="Guardar cliente", command=self._guardar)
        btn_guardar.pack(side=tk.RIGHT, padx=(8, 0))

        btn_cancelar = ttk.Button(frame_botones, text="Cancelar", command=self.destroy)
        btn_cancelar.pack(side=tk.RIGHT)

        self._actualizar_etiqueta_nif()

    def _actualizar_etiqueta_nif(self):
        if self.var_tipo.get() == "empresa":
            self.lbl_nif.config(text="NIF / CIF (*):")
        else:
            self.lbl_nif.config(text="NIF / CIF:")

    def _cargar_datos(self):
        if not self.cliente:
            return
        self.var_tipo.set(self.cliente.tipo)
        self.var_nombre.set(self.cliente.nombre)
        self.var_nif.set(self.cliente.nif)
        self.var_direccion.set(self.cliente.direccion)
        self.var_cp.set(self.cliente.codigo_postal)
        self.var_ciudad.set(self.cliente.ciudad)
        self.var_provincia.set(self.cliente.provincia)
        self.var_telefono.set(self.cliente.telefono)
        self.var_email.set(self.cliente.email)
        self._actualizar_etiqueta_nif()

    def _guardar(self):
        nombre = self.var_nombre.get().strip()
        tipo = self.var_tipo.get()
        nif = self.var_nif.get().strip()

        if not nombre:
            messagebox.showerror("Campo obligatorio", "El nombre del cliente es obligatorio.", parent=self)
            self.ent_nombre.focus_set()
            return

        if tipo == "empresa" and not nif:
            messagebox.showerror("Campo obligatorio", "El NIF es obligatorio para clientes de tipo Empresa.", parent=self)
            return

        cli = Cliente(
            id=self.cliente.id if self.cliente else None,
            nombre=nombre,
            tipo=tipo,
            nif=nif,
            direccion=self.var_direccion.get().strip(),
            codigo_postal=self.var_cp.get().strip(),
            ciudad=self.var_ciudad.get().strip(),
            provincia=self.var_provincia.get().strip(),
            email=self.var_email.get().strip(),
            telefono=self.var_telefono.get().strip(),
            carpeta=self.cliente.carpeta if self.cliente else "",
        )

        try:
            save_cliente(self.conn, cli, self.carpeta_base)
            if self.on_guardado:
                self.on_guardado()
            self.destroy()
        except ValueError as ve:
            messagebox.showwarning("Atención", str(ve), parent=self)
        except Exception as e:
            messagebox.showerror("Error", f"No se pudo guardar el cliente:\n{e}", parent=self)


class PestanaClientes(ttk.Frame):
    def __init__(self, parent, conn, get_carpeta_base_cb: Callable[[], Path]):
        super().__init__(parent, padding="12 12 12 12")
        self.conn = conn
        self.get_carpeta_base = get_carpeta_base_cb

        self._crear_widgets()
        self.recargar()

    def _crear_widgets(self):
        # Barra superior con buscador y botones principales
        frame_top = ttk.Frame(self)
        frame_top.pack(fill=tk.X, pady=(0, 10))

        lbl_buscar = ttk.Label(frame_top, text="Buscar cliente:")
        lbl_buscar.pack(side=tk.LEFT, padx=(0, 6))

        self.var_buscar = tk.StringVar()
        self.var_buscar.trace_add("write", lambda *_: self.recargar())
        ent_buscar = ttk.Entry(frame_top, textvariable=self.var_buscar, width=28)
        ent_buscar.pack(side=tk.LEFT, padx=(0, 12))

        btn_nuevo = ttk.Button(frame_top, text="+ Nuevo cliente", command=self._nuevo_cliente)
        btn_nuevo.pack(side=tk.RIGHT)

        btn_abrir_carpeta = ttk.Button(
            frame_top, text="Abrir carpeta del cliente", command=self._abrir_carpeta_cliente
        )
        btn_abrir_carpeta.pack(side=tk.RIGHT, padx=6)

        btn_borrar = ttk.Button(frame_top, text="Borrar", command=self._borrar_cliente)
        btn_borrar.pack(side=tk.RIGHT, padx=6)

        btn_editar = ttk.Button(frame_top, text="Editar", command=self._editar_cliente)
        btn_editar.pack(side=tk.RIGHT, padx=6)

        # Treeview de Clientes
        columnas = ("nombre", "tipo", "nif", "ciudad", "num_facturas")
        self.tree = ttk.Treeview(self, columns=columnas, show="headings", selectmode="browse")

        self.tree.heading("nombre", text="Nombre / Razón Social")
        self.tree.heading("tipo", text="Tipo")
        self.tree.heading("nif", text="NIF / CIF")
        self.tree.heading("ciudad", text="Ciudad")
        self.tree.heading("num_facturas", text="Nº Facturas")

        self.tree.column("nombre", width=250, anchor=tk.W)
        self.tree.column("tipo", width=110, anchor=tk.CENTER)
        self.tree.column("nif", width=120, anchor=tk.W)
        self.tree.column("ciudad", width=150, anchor=tk.W)
        self.tree.column("num_facturas", width=90, anchor=tk.CENTER)

        scrollbar = ttk.Scrollbar(self, orient=tk.VERTICAL, command=self.tree.yview)
        self.tree.configure(yscrollcommand=scrollbar.set)

        self.tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        scrollbar.pack(side=tk.RIGHT, fill=tk.Y)

        # Doble clic para editar
        self.tree.bind("<Double-1>", lambda _: self._editar_cliente())

    def recargar(self):
        filtro = self.var_buscar.get().strip()
        clientes = get_clientes(self.conn, filtro=filtro)

        for item in self.tree.get_children():
            self.tree.delete(item)

        for c in clientes:
            tipo_desc = "Empresa" if c.tipo == "empresa" else "Particular"
            self.tree.insert(
                "",
                tk.END,
                iid=str(c.id),
                values=(
                    c.nombre,
                    tipo_desc,
                    c.nif or "-",
                    c.ciudad or "-",
                    c.numero_facturas,
                ),
            )

    def _obtener_cliente_seleccionado(self) -> Optional[Cliente]:
        seleccion = self.tree.selection()
        if not seleccion:
            messagebox.showinfo("Selección", "Por favor, seleccione un cliente de la lista.", parent=self)
            return None
        cliente_id = int(seleccion[0])
        return get_cliente(self.conn, cliente_id)

    def _nuevo_cliente(self):
        DialogoCliente(
            self,
            self.conn,
            self.get_carpeta_base(),
            cliente=None,
            on_guardado=self.recargar,
        )

    def _editar_cliente(self):
        cliente = self._obtener_cliente_seleccionado()
        if cliente:
            DialogoCliente(
                self,
                self.conn,
                self.get_carpeta_base(),
                cliente=cliente,
                on_guardado=self.recargar,
            )

    def _borrar_cliente(self):
        cliente = self._obtener_cliente_seleccionado()
        if not cliente:
            return

        if cliente.numero_facturas > 0:
            messagebox.showwarning(
                "No permitido",
                f"No se puede borrar el cliente '{cliente.nombre}' porque tiene {cliente.numero_facturas} factura(s) asociadas.",
                parent=self,
            )
            return

        confirma = messagebox.askyesno(
            "Confirmar borrado",
            f"¿Está seguro de que desea borrar al cliente '{cliente.nombre}'?",
            parent=self,
        )
        if not confirma:
            return

        try:
            delete_cliente(self.conn, cliente.id, self.get_carpeta_base())
            self.recargar()
        except Exception as e:
            messagebox.showerror("Error al borrar", str(e), parent=self)

    def _abrir_carpeta_cliente(self):
        cliente = self._obtener_cliente_seleccionado()
        if not cliente:
            return

        carpeta_base = self.get_carpeta_base()
        nombre_carpeta = cliente.carpeta or cliente.nombre
        ruta_cliente = carpeta_base / "Clientes" / nombre_carpeta
        abrir_en_explorador(ruta_cliente)

