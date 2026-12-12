"""Pestaña de Gastos: guardar las facturas que recibo (tickets, facturas de proveedores)."""

from datetime import datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Optional, Callable
import tkinter as tk
from tkinter import ttk, messagebox, filedialog, simpledialog

from app.calculos import formato_moneda, formato_fecha, redondear
from app.gastos import (
    Gasto,
    calcular_importes,
    base_desde_total,
    guardar_archivo_gasto,
    ruta_absoluta_archivo,
    get_gastos,
    get_gasto,
    save_gasto,
    delete_gasto,
    get_categorias,
    get_proveedores,
    buscar_proveedor,
    get_años_con_datos,
    buscar_proveedor_por_nif,
    buscar_gasto_duplicado,
)
from app.db import get_emisor
from app.lector_facturas import leer_factura
from app.ui.clientes import abrir_en_explorador

TIPOS_ARCHIVO = [
    ("Facturas (PDF o imagen)", "*.pdf *.jpg *.jpeg *.png *.heic *.webp *.tif *.tiff"),
    ("Todos los archivos", "*.*"),
]


def leer_decimal(texto: str, campo: str) -> Decimal:
    """Acepta 1.234,56 / 1234,56 / 1234.56."""
    t = (texto or "").strip().replace("€", "").replace(" ", "")
    if not t:
        return Decimal("0")
    if "," in t and "." in t:
        t = t.replace(".", "").replace(",", ".")
    else:
        t = t.replace(",", ".")
    try:
        return Decimal(t)
    except InvalidOperation:
        raise ValueError(f"'{texto}' no es un número válido en {campo}.")


def _num(d: Decimal) -> str:
    d = Decimal(d)
    s = f"{d:.2f}" if d % 1 else f"{int(d)}"
    return s.replace(".", ",")


class DialogoGasto(tk.Toplevel):
    def __init__(self, parent, conn, carpeta_base: Path, gasto_id: Optional[int] = None,
                 on_guardado: Optional[Callable[[], None]] = None,
                 archivo_inicial: Optional[Path] = None, tabla: str = "gastos"):
        super().__init__(parent)
        self.conn = conn
        self.carpeta_base = carpeta_base
        self.on_guardado = on_guardado
        self.tabla = tabla
        self.es_ingreso = tabla == "ingresos"
        self.gasto = get_gasto(conn, gasto_id, tabla) if gasto_id else Gasto()
        self.archivo_nuevo: Optional[Path] = None

        palabra = "ingreso" if self.es_ingreso else "gasto"
        self.title(f"Editar {palabra}" if gasto_id else f"Nuevo {palabra}")
        self.geometry("640x620")
        self.minsize(580, 520)
        self.transient(parent)
        self.grab_set()

        self._crear_widgets()
        self._cargar()
        self._recalcular()
        if archivo_inicial:
            self.after(50, lambda: self._usar_archivo(Path(archivo_inicial)))

    # ---------- interfaz ----------
    def _crear_widgets(self):
        c = ttk.Frame(self, padding="14 12 14 12")
        c.pack(fill=tk.BOTH, expand=True)

        # Archivo
        fa = ttk.LabelFrame(c, text=" Factura emitida " if self.es_ingreso else " Factura o ticket ",
                            padding="10 8 10 8")
        fa.pack(fill=tk.X, pady=(0, 8))
        self.lbl_archivo = ttk.Label(fa, text="Sin archivo", foreground="#718096")
        self.lbl_archivo.pack(side=tk.LEFT, fill=tk.X, expand=True)
        ttk.Button(fa, text="Ver", command=self._ver_archivo).pack(side=tk.RIGHT, padx=(6, 0))
        ttk.Button(fa, text="📎 Subir archivo…", command=self._elegir_archivo).pack(side=tk.RIGHT)
        self.lbl_lectura = ttk.Label(c, text="", wraplength=580, justify=tk.LEFT)
        self.lbl_lectura.pack(fill=tk.X, pady=(0, 6))

        # Datos
        fd = ttk.LabelFrame(c, text=" Datos del gasto ", padding="10 8 10 8")
        fd.pack(fill=tk.X, pady=(0, 8))
        fd.columnconfigure(1, weight=1)
        fd.columnconfigure(3, weight=1)

        self.var_fecha = tk.StringVar(value=datetime.now().strftime("%d/%m/%Y"))
        self.var_proveedor = tk.StringVar()
        self.var_nif = tk.StringVar()
        self.var_numero = tk.StringVar()
        self.var_concepto = tk.StringVar()
        self.var_categoria = tk.StringVar(value="Otros")

        ttk.Label(fd, text="Fecha (*):").grid(row=0, column=0, sticky=tk.W, pady=3)
        ttk.Entry(fd, textvariable=self.var_fecha, width=12).grid(row=0, column=1, sticky=tk.W, padx=(4, 12))
        ttk.Label(fd, text="Nº factura:").grid(row=0, column=2, sticky=tk.W)
        ttk.Entry(fd, textvariable=self.var_numero, width=18).grid(row=0, column=3, sticky=tk.W, padx=(4, 0))

        ttk.Label(fd, text="Cliente (*):" if self.es_ingreso else "Proveedor (*):").grid(
            row=1, column=0, sticky=tk.W, pady=3)
        self.cb_proveedor = ttk.Combobox(fd, textvariable=self.var_proveedor,
                                         values=get_proveedores(self.conn, self.tabla), width=30)
        self.cb_proveedor.grid(row=1, column=1, sticky=tk.EW, padx=(4, 12))
        self.cb_proveedor.bind("<<ComboboxSelected>>", lambda e: self._autorrellenar())
        self.cb_proveedor.bind("<FocusOut>", lambda e: self._autorrellenar())
        ttk.Label(fd, text="NIF:").grid(row=1, column=2, sticky=tk.W)
        ttk.Entry(fd, textvariable=self.var_nif, width=18).grid(row=1, column=3, sticky=tk.W, padx=(4, 0))

        ttk.Label(fd, text="Concepto:").grid(row=2, column=0, sticky=tk.W, pady=3)
        ttk.Entry(fd, textvariable=self.var_concepto).grid(row=2, column=1, columnspan=3, sticky=tk.EW, padx=(4, 0))

        if not self.es_ingreso:
            ttk.Label(fd, text="Categoría:").grid(row=3, column=0, sticky=tk.W, pady=3)
            ttk.Combobox(fd, textvariable=self.var_categoria, values=get_categorias(self.conn),
                         width=34).grid(row=3, column=1, columnspan=3, sticky=tk.W, padx=(4, 0))

        # Importes
        fi = ttk.LabelFrame(c, text=" Importes ", padding="10 8 10 8")
        fi.pack(fill=tk.X, pady=(0, 8))
        self.var_base = tk.StringVar(value="0,00")
        self.var_tipo_iva = tk.StringVar(value="21")
        self.var_ret = tk.StringVar(value="0")
        for v in (self.var_base, self.var_tipo_iva, self.var_ret):
            v.trace_add("write", lambda *a: self._recalcular())

        ttk.Label(fi, text="Base (sin IVA) €:").grid(row=0, column=0, sticky=tk.W, pady=3)
        ttk.Entry(fi, textvariable=self.var_base, width=12).grid(row=0, column=1, sticky=tk.W, padx=(4, 8))
        ttk.Button(fi, text="Solo sé el total…", command=self._desde_total).grid(row=0, column=2, columnspan=2, sticky=tk.W)

        ttk.Label(fi, text="% IVA:").grid(row=1, column=0, sticky=tk.W, pady=3)
        ttk.Combobox(fi, textvariable=self.var_tipo_iva, values=["21", "10", "4", "0"],
                     width=6).grid(row=1, column=1, sticky=tk.W, padx=(4, 8))
        ttk.Label(fi, text="% Retención IRPF:").grid(row=1, column=2, sticky=tk.W)
        ttk.Combobox(fi, textvariable=self.var_ret, values=["0", "7", "15", "19"],
                     width=6).grid(row=1, column=3, sticky=tk.W, padx=(4, 0))

        self.lbl_calculo = ttk.Label(fi, text="", font=("Helvetica", 10, "bold"), foreground="#1A365D")
        self.lbl_calculo.grid(row=2, column=0, columnspan=4, sticky=tk.W, pady=(8, 0))
        ttk.Label(
            fi,
            text=("La retención es la que te descuenta el cliente si es una empresa o un profesional."
                  if self.es_ingreso else
                  "La retención solo se usa si el proveedor es un profesional que te la aplica (p. ej. gestoría)."),
            foreground="#718096", font=("Helvetica", 8),
        ).grid(row=3, column=0, columnspan=4, sticky=tk.W)

        # Notas
        ttk.Label(c, text="Notas:").pack(anchor=tk.W)
        self.txt_notas = tk.Text(c, height=3)
        self.txt_notas.pack(fill=tk.BOTH, expand=True)

        fb = ttk.Frame(c)
        fb.pack(fill=tk.X, pady=(10, 0))
        ttk.Button(fb, text="Guardar gasto", command=self._guardar).pack(side=tk.RIGHT, padx=(8, 0))
        ttk.Button(fb, text="Cancelar", command=self.destroy).pack(side=tk.RIGHT)

    def _cargar(self):
        g = self.gasto
        if not g.id:
            return
        self.var_fecha.set(formato_fecha(g.fecha))
        self.var_proveedor.set(g.proveedor)
        self.var_nif.set(g.nif_proveedor)
        self.var_numero.set(g.numero_factura)
        self.var_concepto.set(g.concepto)
        self.var_categoria.set(g.categoria)
        self.var_base.set(_num(g.base) if g.base % 1 == 0 else f"{g.base:.2f}".replace(".", ","))
        self.var_tipo_iva.set(_num(g.tipo_iva))
        self.var_ret.set(_num(g.porcentaje_retencion))
        self.txt_notas.insert("1.0", g.notas)
        self._mostrar_archivo()

    def _mostrar_archivo(self):
        if self.archivo_nuevo:
            self.lbl_archivo.config(text=f"Nuevo: {self.archivo_nuevo.name}", foreground="#2F855A")
        elif self.gasto.archivo:
            self.lbl_archivo.config(text=Path(self.gasto.archivo).name, foreground="#1A365D")
        else:
            self.lbl_archivo.config(text="Sin archivo", foreground="#718096")

    # ---------- acciones ----------
    def _elegir_archivo(self):
        ruta = filedialog.askopenfilename(parent=self, title="Elegir factura de gasto",
                                          filetypes=TIPOS_ARCHIVO)
        if ruta:
            self._usar_archivo(Path(ruta))

    def _usar_archivo(self, ruta: Path):
        self.archivo_nuevo = ruta
        self._mostrar_archivo()
        if ruta.suffix.lower() != ".pdf":
            self.lbl_lectura.config(
                text="ℹ️ Las fotos no se pueden leer automáticamente: rellene los datos mirando el ticket (botón «Ver»).",
                foreground="#4A5568")
            return
        if self.gasto.id and not messagebox.askyesno(
            "Leer factura", "¿Quiere rellenar los datos de este gasto con lo que se lea del PDF?", parent=self
        ):
            return
        self.config(cursor="watch")
        self.update_idletasks()
        try:
            emisor = get_emisor(self.conn)
            datos = leer_factura(ruta, mi_nif=emisor.nif if emisor else "",
                                 mi_nombre=emisor.nombre if emisor else "")
        finally:
            self.config(cursor="")
        self._aplicar_lectura(datos)

    def _aplicar_lectura(self, d):
        if d.sin_texto:
            self.lbl_lectura.config(text="⚠️ " + " ".join(d.avisos), foreground="#C05621")
            return
        conocido = buscar_proveedor_por_nif(self.conn, d.nif, self.tabla)
        if d.fecha:
            self.var_fecha.set(formato_fecha(d.fecha))
        if conocido:
            self.var_proveedor.set(conocido["proveedor"])
        elif d.proveedor:
            self.var_proveedor.set(d.proveedor)
        if d.nif:
            self.var_nif.set(d.nif)
        if d.numero:
            self.var_numero.set(d.numero)
        if d.concepto and not self.var_concepto.get().strip():
            self.var_concepto.set(d.concepto)
        categoria = (conocido or {}).get("categoria") or d.categoria
        if categoria:
            self.var_categoria.set(categoria)
        if d.tipo_iva is not None:
            self.var_tipo_iva.set(_num(d.tipo_iva))
        self.var_ret.set(_num(d.retencion_pct or Decimal("0")))
        if d.base is not None:
            self.var_base.set(f"{d.base:.2f}".replace(".", ","))
        texto = "✅ Datos leídos del PDF. Revíselos antes de guardar."
        color = "#2F855A"
        if d.total is not None:
            texto += f"  (Total en la factura: {formato_moneda(d.total)})"
        if d.avisos:
            texto += "\n⚠️ " + "  ".join(d.avisos)
            color = "#C05621"
        self.lbl_lectura.config(text=texto, foreground=color)

    def _ver_archivo(self):
        if self.archivo_nuevo:
            abrir_en_explorador(self.archivo_nuevo)
            return
        ruta = ruta_absoluta_archivo(self.carpeta_base, self.gasto.archivo)
        if ruta and ruta.exists():
            abrir_en_explorador(ruta)
        else:
            messagebox.showinfo("Sin archivo", "Este gasto no tiene archivo adjunto.", parent=self)

    def _autorrellenar(self):
        datos = buscar_proveedor(self.conn, self.var_proveedor.get(), self.tabla)
        if not datos:
            return
        if not self.var_nif.get().strip():
            self.var_nif.set(datos["nif"])
        if self.var_categoria.get() in ("", "Otros") and datos["categoria"]:
            self.var_categoria.set(datos["categoria"])
        if not self.gasto.id:
            self.var_tipo_iva.set(_num(Decimal(datos["tipo_iva"] or "21")))
            self.var_ret.set(_num(Decimal(datos["retencion"] or "0")))

    def _leer_importes(self):
        base = leer_decimal(self.var_base.get(), "Base")
        tipo = leer_decimal(self.var_tipo_iva.get(), "% IVA")
        ret = leer_decimal(self.var_ret.get(), "% Retención")
        return base, tipo, ret

    def _recalcular(self):
        try:
            base, tipo, ret = self._leer_importes()
            iva, r, total = calcular_importes(base, tipo, ret)
            txt = f"IVA: {formato_moneda(iva)}"
            if r:
                txt += f"   Retención: -{formato_moneda(r)}"
            txt += f"   TOTAL: {formato_moneda(total)}"
            self.lbl_calculo.config(text=txt, foreground="#1A365D")
        except ValueError:
            self.lbl_calculo.config(text="Revise los importes", foreground="#C53030")

    def _desde_total(self):
        t = simpledialog.askstring("Calcular desde el total",
                                   "Importe total pagado (con IVA):", parent=self)
        if not t:
            return
        try:
            total = leer_decimal(t, "Total")
            _, tipo, ret = self._leer_importes()
            self.var_base.set(f"{base_desde_total(total, tipo, ret):.2f}".replace(".", ","))
        except ValueError as e:
            messagebox.showerror("Importe no válido", str(e), parent=self)

    def _guardar(self):
        try:
            base, tipo, ret = self._leer_importes()
            iva, r, total = calcular_importes(base, tipo, ret)
            g = self.gasto
            g.fecha = self.var_fecha.get()
            g.proveedor = self.var_proveedor.get()
            g.nif_proveedor = self.var_nif.get()
            g.numero_factura = self.var_numero.get()
            g.concepto = self.var_concepto.get()
            g.categoria = "Ingreso" if self.es_ingreso else (self.var_categoria.get().strip() or "Otros")
            g.base, g.tipo_iva, g.iva = redondear(base), tipo, iva
            g.porcentaje_retencion, g.retencion, g.total = ret, r, total
            g.notas = self.txt_notas.get("1.0", tk.END).strip()
            if not g.proveedor.strip():
                raise ValueError("El cliente es obligatorio." if self.es_ingreso else "El proveedor es obligatorio.")
            from app.calculos import parse_fecha
            g.fecha = parse_fecha(g.fecha)
            if base == 0 and not messagebox.askyesno(
                "Importe a cero", "La base del gasto es 0 €. ¿Guardar igualmente?", parent=self
            ):
                return
            if not self.archivo_nuevo and not g.archivo and not messagebox.askyesno(
                "Sin archivo",
                "No ha subido el archivo de la factura.\n¿Guardar sin archivo?",
                parent=self,
            ):
                return
            duplicado = buscar_gasto_duplicado(self.conn, g, self.tabla)
            if duplicado and not messagebox.askyesno(
                "Posible factura repetida",
                f"Ya tiene guardada la factura {duplicado.numero_factura} de {duplicado.proveedor} "
                f"({formato_fecha(duplicado.fecha)}, {formato_moneda(duplicado.total)}).\n\n¿Guardarla otra vez?",
                icon="warning", parent=self,
            ):
                return
            if self.archivo_nuevo:
                g.archivo = guardar_archivo_gasto(self.archivo_nuevo, self.carpeta_base, g, self.tabla)
            save_gasto(self.conn, g, self.tabla)
        except ValueError as e:
            messagebox.showwarning("Atención", str(e), parent=self)
            return
        except Exception as e:
            messagebox.showerror("Error", f"No se pudo guardar el gasto:\n{e}", parent=self)
            return
        if self.on_guardado:
            self.on_guardado()
        self.destroy()


class PestanaGastos(ttk.Frame):
    def __init__(self, parent, conn, get_carpeta_base_cb: Callable[[], Path]):
        super().__init__(parent, padding="12 10 12 10")
        self.conn = conn
        self.get_carpeta_base = get_carpeta_base_cb
        self._crear_widgets()
        self.recargar()

    def _crear_widgets(self):
        ff = ttk.LabelFrame(self, text=" Filtros ", padding="8 6 8 6")
        ff.pack(fill=tk.X, pady=(0, 8))

        ttk.Label(ff, text="Año:").pack(side=tk.LEFT)
        self.var_año = tk.StringVar(value=str(datetime.now().year))
        self.cb_año = ttk.Combobox(ff, textvariable=self.var_año, width=7, state="readonly")
        self.cb_año.pack(side=tk.LEFT, padx=(4, 12))

        ttk.Label(ff, text="Trimestre:").pack(side=tk.LEFT)
        self.var_trim = tk.StringVar(value="Todos")
        ttk.Combobox(ff, textvariable=self.var_trim, width=7, state="readonly",
                     values=["Todos", "T1", "T2", "T3", "T4"]).pack(side=tk.LEFT, padx=(4, 12))

        ttk.Label(ff, text="Categoría:").pack(side=tk.LEFT)
        self.var_cat = tk.StringVar(value="Todas")
        self.cb_cat = ttk.Combobox(ff, textvariable=self.var_cat, width=24, state="readonly")
        self.cb_cat.pack(side=tk.LEFT, padx=(4, 12))

        ttk.Label(ff, text="Buscar:").pack(side=tk.LEFT)
        self.var_buscar = tk.StringVar()
        e = ttk.Entry(ff, textvariable=self.var_buscar, width=18)
        e.pack(side=tk.LEFT, padx=(4, 0))

        for w in (self.cb_año,):
            w.bind("<<ComboboxSelected>>", lambda _: self.recargar())
        self.var_trim.trace_add("write", lambda *a: self.recargar())
        self.var_cat.trace_add("write", lambda *a: self.recargar())
        self.var_buscar.trace_add("write", lambda *a: self.recargar())

        fb = ttk.Frame(self)
        fb.pack(fill=tk.X, pady=(0, 6))
        ttk.Button(fb, text="📄 Subir facturas PDF…", command=self._subir_pdfs).pack(side=tk.LEFT, padx=(0, 6))
        ttk.Button(fb, text="➕ Gasto a mano", command=self._nuevo).pack(side=tk.LEFT, padx=(0, 6))
        ttk.Button(fb, text="Editar", command=self._editar).pack(side=tk.LEFT, padx=(0, 6))
        ttk.Button(fb, text="Borrar", command=self._borrar).pack(side=tk.LEFT, padx=(0, 6))
        ttk.Button(fb, text="Abrir carpeta de gastos", command=self._abrir_carpeta).pack(side=tk.RIGHT)
        ttk.Button(fb, text="📎 Ver archivo", command=self._ver_archivo).pack(side=tk.RIGHT, padx=(0, 6))

        cols = ("fecha", "proveedor", "concepto", "categoria", "base", "iva", "total", "archivo")
        cont = ttk.Frame(self)
        cont.pack(fill=tk.BOTH, expand=True)
        self.tree = ttk.Treeview(cont, columns=cols, show="headings", selectmode="browse")
        cab = {"fecha": ("Fecha", 90, tk.CENTER), "proveedor": ("Proveedor", 170, tk.W),
               "concepto": ("Concepto", 190, tk.W), "categoria": ("Categoría", 150, tk.W),
               "base": ("Base (€)", 90, tk.E), "iva": ("IVA (€)", 80, tk.E),
               "total": ("Total (€)", 95, tk.E), "archivo": ("📎", 35, tk.CENTER)}
        for k, (t, w, a) in cab.items():
            self.tree.heading(k, text=t)
            self.tree.column(k, width=w, anchor=a)
        sb = ttk.Scrollbar(cont, orient=tk.VERTICAL, command=self.tree.yview)
        self.tree.configure(yscrollcommand=sb.set)
        self.tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        sb.pack(side=tk.RIGHT, fill=tk.Y)
        self.tree.bind("<Double-1>", lambda _: self._editar())

        self.lbl_totales = ttk.Label(self, text="", font=("Helvetica", 10, "bold"), foreground="#1A365D")
        self.lbl_totales.pack(anchor=tk.E, pady=(8, 0))

    def recargar(self):
        años = [str(a) for a in get_años_con_datos(self.conn)]
        self.cb_año.config(values=años)
        if self.var_año.get() not in años:
            self.var_año.set(años[0])
        self.cb_cat.config(values=["Todas"] + get_categorias(self.conn))

        trim = self.var_trim.get()
        cat = self.var_cat.get()
        gastos = get_gastos(
            self.conn,
            año=int(self.var_año.get()),
            trimestre=int(trim[1]) if trim in ("T1", "T2", "T3", "T4") else None,
            categoria=None if cat in ("", "Todas") else cat,
            texto=self.var_buscar.get(),
        )
        self.tree.delete(*self.tree.get_children())
        base = iva = total = Decimal("0")
        for g in gastos:
            self.tree.insert("", tk.END, iid=str(g.id), values=(
                formato_fecha(g.fecha), g.proveedor, g.concepto, g.categoria,
                formato_moneda(g.base), formato_moneda(g.iva), formato_moneda(g.total),
                "📎" if g.archivo else "",
            ))
            base += g.base
            iva += g.iva
            total += g.total
        self.lbl_totales.config(
            text=f"{len(gastos)} gasto(s)   ·   Base: {formato_moneda(base)}   ·   "
                 f"IVA soportado: {formato_moneda(iva)}   ·   Total: {formato_moneda(total)}"
        )

    def _seleccionado(self) -> Optional[int]:
        sel = self.tree.selection()
        if not sel:
            messagebox.showinfo("Seleccione un gasto", "Seleccione primero un gasto de la lista.", parent=self)
            return None
        return int(sel[0])

    def _subir_pdfs(self):
        rutas = filedialog.askopenfilenames(parent=self, title="Elegir facturas de gastos",
                                            filetypes=TIPOS_ARCHIVO)
        for i, ruta in enumerate(rutas, start=1):
            d = DialogoGasto(self, self.conn, self.get_carpeta_base(), on_guardado=self.recargar,
                             archivo_inicial=Path(ruta))
            if len(rutas) > 1:
                d.title(f"Nuevo gasto ({i} de {len(rutas)}) — {Path(ruta).name}")
            self.wait_window(d)

    def _nuevo(self):
        DialogoGasto(self, self.conn, self.get_carpeta_base(), on_guardado=self.recargar)

    def _editar(self):
        gid = self._seleccionado()
        if gid:
            DialogoGasto(self, self.conn, self.get_carpeta_base(), gasto_id=gid, on_guardado=self.recargar)

    def _borrar(self):
        gid = self._seleccionado()
        if not gid:
            return
        g = get_gasto(self.conn, gid)
        if not messagebox.askyesno(
            "Borrar gasto",
            f"¿Borrar el gasto de {g.proveedor} ({formato_fecha(g.fecha)}, {formato_moneda(g.total)})?\n\n"
            "Si tiene archivo, no se elimina: se mueve a la carpeta Gastos\\Papelera.",
            icon="warning", parent=self,
        ):
            return
        try:
            delete_gasto(self.conn, gid, self.get_carpeta_base())
        except Exception as e:
            messagebox.showerror("Error", f"No se pudo borrar:\n{e}", parent=self)
        self.recargar()

    def _ver_archivo(self):
        gid = self._seleccionado()
        if not gid:
            return
        g = get_gasto(self.conn, gid)
        ruta = ruta_absoluta_archivo(self.get_carpeta_base(), g.archivo)
        if ruta and ruta.exists():
            abrir_en_explorador(ruta)
        else:
            messagebox.showinfo("Sin archivo", "Este gasto no tiene archivo adjunto.", parent=self)

    def _abrir_carpeta(self):
        abrir_en_explorador(self.get_carpeta_base() / "Gastos")
