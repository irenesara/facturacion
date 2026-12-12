"""Diálogo de configuración de 'Mis datos' (Emisor / Autónoma)."""

import tkinter as tk
from tkinter import ttk, messagebox, filedialog
from decimal import Decimal
from pathlib import Path
from typing import Optional, Callable
from PIL import Image, ImageTk

from app.models import Emisor
from app.db import get_emisor, save_emisor, is_emisor_completo
from app.config import get_carpeta_base, set_carpeta_base


def obtener_thumbnail(ruta_logo: str, max_w: int = 180, max_h: int = 65) -> Optional[ImageTk.PhotoImage]:
    """Carga y genera una miniatura PhotoImage de un archivo de imagen."""
    if not ruta_logo:
        return None
    p = Path(ruta_logo)
    if not p.is_file():
        return None
    try:
        img = Image.open(str(p))
        img.thumbnail((max_w, max_h), Image.Resampling.LANCZOS)
        return ImageTk.PhotoImage(img)
    except Exception:
        return None


class VentanaMisDatos(tk.Toplevel):
    def __init__(
        self,
        parent: tk.Tk,
        conn,
        es_primer_arranque: bool = False,
        on_guardar: Optional[Callable[[Emisor], None]] = None,
    ):
        super().__init__(parent)
        self.conn = conn
        self.es_primer_arranque = es_primer_arranque
        self.on_guardar = on_guardar

        self.title("Mis datos de autónoma / Emisor")
        self.geometry("580x740")
        self.minsize(540, 680)
        self.transient(parent)
        self.grab_set()

        self._img_preview_ref = None  # Mantener referencia para Tkinter

        # Si es primer arranque, no permitir cerrar sin guardar obligatorios
        self.protocol("WM_DELETE_WINDOW", self._on_cerrar)

        self._crear_widgets()
        self._cargar_datos()

        self.focus_set()

    def _crear_widgets(self):
        contenedor = ttk.Frame(self, padding="14 12 14 12")
        contenedor.pack(fill=tk.BOTH, expand=True)

        if self.es_primer_arranque:
            lbl_aviso = ttk.Label(
                contenedor,
                text="¡Bienvenida! Configure sus datos fiscales como autónoma.\nLos campos marcados con (*) son obligatorios.",
                font=("Helvetica", 9, "bold"),
                foreground="#1A365D",
                justify=tk.LEFT,
            )
            lbl_aviso.pack(fill=tk.X, pady=(0, 10))

        # -------------------------------------------------------------
        # 1. SECCIÓN DE LOGOTIPO VISUAL
        # -------------------------------------------------------------
        frame_logo = ttk.LabelFrame(
            contenedor, text=" Logotipo para las facturas (opcional) ", padding="10 8 10 8"
        )
        frame_logo.pack(fill=tk.X, pady=(0, 10))

        self.var_logo = tk.StringVar()

        # Cuadro de previsualización del logo
        self.lbl_logo_preview = tk.Label(
            frame_logo,
            text="📷 Sin logotipo\n(Haga clic en 'Seleccionar imagen')",
            font=("Helvetica", 8),
            bg="#EDF2F7",
            fg="#4A5568",
            width=26,
            height=4,
            relief=tk.GROOVE,
        )
        self.lbl_logo_preview.pack(side=tk.LEFT, padx=(0, 14))

        frame_acciones_logo = ttk.Frame(frame_logo)
        frame_acciones_logo.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

        btn_sel_logo = ttk.Button(
            frame_acciones_logo,
            text="🖼️ Seleccionar logotipo...",
            command=self._seleccionar_logo,
        )
        btn_sel_logo.pack(anchor=tk.W, pady=(0, 4))

        btn_del_logo = ttk.Button(
            frame_acciones_logo,
            text="🗑️ Quitar logotipo",
            command=self._quitar_logo,
        )
        btn_del_logo.pack(anchor=tk.W, pady=(0, 4))

        lbl_info_logo = ttk.Label(
            frame_acciones_logo,
            text="Formatos admitidos: PNG, JPG, JPEG.\nAparecerá en la cabecera del PDF.",
            font=("Helvetica", 8),
            foreground="#718096",
        )
        lbl_info_logo.pack(anchor=tk.W)

        # -------------------------------------------------------------
        # 2. SECCIÓN DE DATOS FISCALES Y DE CONTACTO
        # -------------------------------------------------------------
        frame_form = ttk.LabelFrame(
            contenedor, text=" Datos fiscales y de contacto ", padding="10 8 10 8"
        )
        frame_form.pack(fill=tk.BOTH, expand=True)

        self.var_nombre = tk.StringVar()
        self.var_nif = tk.StringVar()
        self.var_direccion = tk.StringVar()
        self.var_cp = tk.StringVar()
        self.var_ciudad = tk.StringVar()
        self.var_provincia = tk.StringVar()
        self.var_telefono = tk.StringVar()
        self.var_email = tk.StringVar()
        self.var_iban = tk.StringVar()
        self.var_retencion = tk.StringVar(value="15")
        self.var_iva_defecto = tk.StringVar(value="21")
        self.var_carpeta_base = tk.StringVar(value=str(get_carpeta_base()))

        row = 0
        def agregar_fila(etiqueta: str, var: tk.StringVar, obligatoria: bool = False, ancho: int = 38):
            nonlocal row
            txt = f"{etiqueta} (*):" if obligatoria else f"{etiqueta}:"
            lbl = ttk.Label(frame_form, text=txt)
            lbl.grid(row=row, column=0, sticky=tk.W, pady=3)
            ent = ttk.Entry(frame_form, textvariable=var, width=ancho)
            ent.grid(row=row, column=1, sticky=tk.W, pady=3, padx=(8, 0))
            row += 1
            return ent

        self.ent_nombre = agregar_fila("Nombre / Razón Social", self.var_nombre, obligatoria=True)
        agregar_fila("NIF / CIF", self.var_nif, obligatoria=True, ancho=18)
        agregar_fila("Dirección", self.var_direccion, obligatoria=True)
        agregar_fila("Código Postal", self.var_cp, ancho=12)
        agregar_fila("Ciudad / Población", self.var_ciudad, ancho=24)
        agregar_fila("Provincia", self.var_provincia, ancho=24)
        agregar_fila("Teléfono", self.var_telefono, ancho=18)
        agregar_fila("Correo electrónico", self.var_email, ancho=32)
        agregar_fila("IBAN bancario", self.var_iban, ancho=32)

        # Porcentaje de retención
        lbl_ret = ttk.Label(frame_form, text="% Retención IRPF por defecto:")
        lbl_ret.grid(row=row, column=0, sticky=tk.W, pady=3)
        cb_ret = ttk.Combobox(frame_form, textvariable=self.var_retencion, values=["15", "7", "0"], width=8)
        cb_ret.grid(row=row, column=1, sticky=tk.W, pady=3, padx=(8, 0))
        row += 1

        # IVA por defecto
        lbl_iva_def = ttk.Label(frame_form, text="Tipo de IVA por defecto (%):")
        lbl_iva_def.grid(row=row, column=0, sticky=tk.W, pady=3)
        cb_iva_def = ttk.Combobox(
            frame_form, textvariable=self.var_iva_defecto, values=["21", "10", "4", "0"], width=8, state="readonly"
        )
        cb_iva_def.grid(row=row, column=1, sticky=tk.W, pady=3, padx=(8, 0))
        row += 1

        # Carpeta Base
        lbl_base = ttk.Label(frame_form, text="Carpeta de datos:")
        lbl_base.grid(row=row, column=0, sticky=tk.W, pady=3)

        frame_base = ttk.Frame(frame_form)
        frame_base.grid(row=row, column=1, sticky=tk.W, pady=3, padx=(8, 0))
        ent_base = ttk.Entry(frame_base, textvariable=self.var_carpeta_base, width=22, state="readonly")
        ent_base.pack(side=tk.LEFT)
        btn_base = ttk.Button(frame_base, text="Cambiar...", width=9, command=self._seleccionar_carpeta_base)
        btn_base.pack(side=tk.LEFT, padx=(4, 0))
        row += 1

        # -------------------------------------------------------------
        # 3. BOTONES INFERIORES
        # -------------------------------------------------------------
        frame_botones = ttk.Frame(contenedor)
        frame_botones.pack(fill=tk.X, pady=(12, 0))

        btn_guardar = ttk.Button(frame_botones, text="Guardar datos", command=self._guardar)
        btn_guardar.pack(side=tk.RIGHT, padx=(8, 0))

        if not self.es_primer_arranque:
            btn_cancelar = ttk.Button(frame_botones, text="Cancelar", command=self.destroy)
            btn_cancelar.pack(side=tk.RIGHT)

    def _actualizar_preview_logo(self):
        ruta = self.var_logo.get().strip()
        thumb = obtener_thumbnail(ruta, max_w=180, max_h=65)
        if thumb:
            self._img_preview_ref = thumb
            self.lbl_logo_preview.config(image=thumb, text="")
        else:
            self._img_preview_ref = None
            self.lbl_logo_preview.config(
                image="",
                text="📷 Sin logotipo\n(Haga clic en 'Seleccionar imagen')",
            )

    def _cargar_datos(self):
        emisor = get_emisor(self.conn)
        if emisor:
            self.var_nombre.set(emisor.nombre)
            self.var_nif.set(emisor.nif)
            self.var_direccion.set(emisor.direccion)
            self.var_cp.set(emisor.codigo_postal)
            self.var_ciudad.set(emisor.ciudad)
            self.var_provincia.set(emisor.provincia)
            self.var_telefono.set(emisor.telefono)
            self.var_email.set(emisor.email)
            self.var_iban.set(emisor.iban)
            self.var_retencion.set(str(emisor.porcentaje_retencion))
            tipo_iva_int = int(emisor.iva_por_defecto) if emisor.iva_por_defecto % 1 == 0 else emisor.iva_por_defecto
            self.var_iva_defecto.set(str(tipo_iva_int))
            self.var_logo.set(emisor.ruta_logo)
            if emisor.carpeta_base:
                self.var_carpeta_base.set(emisor.carpeta_base)
        self._actualizar_preview_logo()

    def _seleccionar_logo(self):
        archivo = filedialog.askopenfilename(
            parent=self,
            title="Seleccionar logotipo",
            filetypes=[("Imágenes", "*.png;*.jpg;*.jpeg"), ("Todos los archivos", "*.*")],
        )
        if archivo:
            self.var_logo.set(archivo)
            self._actualizar_preview_logo()

    def _quitar_logo(self):
        self.var_logo.set("")
        self._actualizar_preview_logo()

    def _seleccionar_carpeta_base(self):
        carpeta = filedialog.askdirectory(
            parent=self,
            title="Seleccionar carpeta de trabajo de Facturación",
            initialdir=self.var_carpeta_base.get(),
        )
        if carpeta:
            self.var_carpeta_base.set(carpeta)

    def _guardar(self):
        nombre = self.var_nombre.get().strip()
        nif = self.var_nif.get().strip()
        direccion = self.var_direccion.get().strip()

        if not nombre:
            messagebox.showerror("Campo obligatorio", "El Nombre o Razón Social es obligatorio.", parent=self)
            self.ent_nombre.focus_set()
            return
        if not nif:
            messagebox.showerror("Campo obligatorio", "El NIF o CIF es obligatorio.", parent=self)
            return
        if not direccion:
            messagebox.showerror("Campo obligatorio", "La dirección es obligatoria.", parent=self)
            return

        try:
            porc_ret = Decimal(self.var_retencion.get().replace(",", "."))
            if porc_ret < Decimal("0"):
                raise ValueError()
        except Exception:
            messagebox.showerror("Dato inválido", "El porcentaje de retención debe ser un número mayor o igual a 0.", parent=self)
            return

        try:
            iva_def = Decimal(self.var_iva_defecto.get().replace(",", "."))
        except Exception:
            iva_def = Decimal("21")

        nueva_carpeta = Path(self.var_carpeta_base.get().strip())
        if not nueva_carpeta.exists():
            try:
                nueva_carpeta.mkdir(parents=True, exist_ok=True)
            except Exception as e:
                messagebox.showerror("Error de carpeta", f"No se pudo crear la carpeta base:\n{e}", parent=self)
                return

        # Actualizar config.json si cambió
        set_carpeta_base(nueva_carpeta)

        emisor = Emisor(
            nombre=nombre,
            nif=nif,
            direccion=direccion,
            codigo_postal=self.var_cp.get().strip(),
            ciudad=self.var_ciudad.get().strip(),
            provincia=self.var_provincia.get().strip(),
            telefono=self.var_telefono.get().strip(),
            email=self.var_email.get().strip(),
            iban=self.var_iban.get().strip(),
            porcentaje_retencion=porc_ret,
            ruta_logo=self.var_logo.get().strip(),
            carpeta_base=str(nueva_carpeta),
            iva_por_defecto=iva_def,
        )

        try:
            save_emisor(self.conn, emisor)
            messagebox.showinfo("Datos guardados", "Los datos del emisor se han guardado correctamente.", parent=self)
            if self.on_guardar:
                self.on_guardar(emisor)
            self.destroy()
        except Exception as e:
            messagebox.showerror("Error al guardar", f"No se pudieron guardar los datos:\n{e}", parent=self)

    def _on_cerrar(self):
        if self.es_primer_arranque:
            if not is_emisor_completo(self.conn):
                resp = messagebox.askyesno(
                    "Salir",
                    "No se han guardado los datos del emisor requeridos.\n¿Desea salir del programa?",
                    parent=self,
                )
                if resp:
                    self.master.destroy()
                return
        self.destroy()
