"""Pestaña Ingresos: facturas emitidas con el programa + ingresos añadidos (a mano o desde PDF)."""

from datetime import datetime
from pathlib import Path
from typing import Callable, Optional, Tuple
import tkinter as tk
from tkinter import ttk, messagebox, filedialog

from app.calculos import formato_moneda, formato_fecha
from app.gastos import (
    get_ingresos,
    resumir_ingresos,
    get_años_con_datos,
    get_gasto,
    delete_gasto,
    ruta_absoluta_archivo,
)
from app.ui.clientes import abrir_en_explorador
from app.ui.gastos import DialogoGasto, TIPOS_ARCHIVO


def _pct(t) -> str:
    return (f"{t:.2f}".rstrip("0").rstrip(".")).replace(".", ",")


class PestanaIngresos(ttk.Frame):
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
        self.cb_año.bind("<<ComboboxSelected>>", lambda _: self.recargar())
        ttk.Label(ff, text="Trimestre:").pack(side=tk.LEFT)
        self.var_trim = tk.StringVar(value="Todos")
        ttk.Combobox(ff, textvariable=self.var_trim, width=7, state="readonly",
                     values=["Todos", "T1", "T2", "T3", "T4"]).pack(side=tk.LEFT, padx=(4, 12))
        ttk.Label(ff, text="Buscar:").pack(side=tk.LEFT)
        self.var_buscar = tk.StringVar()
        ttk.Entry(ff, textvariable=self.var_buscar, width=22).pack(side=tk.LEFT, padx=(4, 0))
        self.var_trim.trace_add("write", lambda *a: self.recargar())
        self.var_buscar.trace_add("write", lambda *a: self.recargar())

        fb = ttk.Frame(self)
        fb.pack(fill=tk.X, pady=(0, 6))
        ttk.Button(fb, text="📄 Subir facturas emitidas PDF…", command=self._subir_pdfs).pack(side=tk.LEFT, padx=(0, 6))
        ttk.Button(fb, text="➕ Ingreso a mano", command=self._nuevo).pack(side=tk.LEFT, padx=(0, 6))
        ttk.Button(fb, text="Editar", command=self._editar).pack(side=tk.LEFT, padx=(0, 6))
        ttk.Button(fb, text="Borrar", command=self._borrar).pack(side=tk.LEFT, padx=(0, 6))
        ttk.Button(fb, text="📎 Ver archivo", command=self._ver_archivo).pack(side=tk.RIGHT)

        cols = ("fecha", "numero", "cliente", "base", "tipos", "iva", "retencion", "total", "origen")
        cont = ttk.Frame(self)
        cont.pack(fill=tk.BOTH, expand=True)
        self.tree = ttk.Treeview(cont, columns=cols, show="headings", selectmode="browse")
        cab = {"fecha": ("Fecha", 85, tk.CENTER), "numero": ("Nº factura", 95, tk.CENTER),
               "cliente": ("Cliente", 165, tk.W), "base": ("Base (€)", 90, tk.E),
               "tipos": ("% IVA", 60, tk.CENTER), "iva": ("IVA (€)", 85, tk.E),
               "retencion": ("Retención (€)", 95, tk.E), "total": ("Total (€)", 95, tk.E),
               "origen": ("Origen", 125, tk.CENTER)}
        for k, (t, w, a) in cab.items():
            self.tree.heading(k, text=t)
            self.tree.column(k, width=w, anchor=a)
        sb = ttk.Scrollbar(cont, orient=tk.VERTICAL, command=self.tree.yview)
        self.tree.configure(yscrollcommand=sb.set)
        self.tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        sb.pack(side=tk.RIGHT, fill=tk.Y)
        self.tree.bind("<Double-1>", lambda _: self._editar())

        fr = ttk.LabelFrame(self, text=" Total de lo que se ve en la lista ", padding="10 6 10 8")
        fr.pack(fill=tk.X, pady=(8, 0))
        self.lbl_total = ttk.Label(fr, text="", font=("Helvetica", 11, "bold"), foreground="#1A365D")
        self.lbl_total.pack(anchor=tk.W)
        self.lbl_desglose = ttk.Label(fr, text="", justify=tk.LEFT)
        self.lbl_desglose.pack(anchor=tk.W, pady=(4, 0))
        ttk.Label(self, text="Las facturas hechas con el programa salen solas (emitidas y cobradas). "
                             "Añade aquí las que hayas hecho fuera: facturas antiguas o de otro programa.",
                  foreground="#718096", font=("Helvetica", 8)).pack(anchor=tk.W, pady=(4, 0))

    def recargar(self):
        años = [str(a) for a in get_años_con_datos(self.conn)]
        self.cb_año.config(values=años)
        if self.var_año.get() not in años:
            self.var_año.set(años[0])
        trim = self.var_trim.get()
        filas = get_ingresos(self.conn, año=int(self.var_año.get()),
                             trimestre=int(trim[1]) if trim in ("T1", "T2", "T3", "T4") else None,
                             texto=self.var_buscar.get())
        self.tree.delete(*self.tree.get_children())
        for f in filas:
            tipos = " / ".join(_pct(t) for t in sorted(f.desglose, reverse=True))
            origen = "📎 Añadido" if f.archivo and f.origen == "añadido" else (
                "Añadido" if f.origen == "añadido" else ("Programa ✓ cobrada" if f.estado == "cobrada" else "Programa"))
            self.tree.insert("", tk.END, iid=f"{f.origen}:{f.id}", values=(
                formato_fecha(f.fecha), f.numero, f.cliente, formato_moneda(f.base), tipos,
                formato_moneda(f.iva), formato_moneda(f.retencion), formato_moneda(f.total), origen))
        r = resumir_ingresos(filas)
        self.lbl_total.config(
            text=f"{r['num']} factura(s)   ·   Base: {formato_moneda(r['base'])}   ·   IVA: {formato_moneda(r['iva'])}"
                 f"   ·   Retención: {formato_moneda(r['retencion'])}   ·   Total: {formato_moneda(r['total'])}")
        if r["desglose"]:
            lineas = [f"IVA {_pct(t)} %:   base {formato_moneda(b)}   →   cuota {formato_moneda(c)}"
                      for t, b, c in r["desglose"]]
            self.lbl_desglose.config(text="\n".join(lineas))
        else:
            self.lbl_desglose.config(text="No hay ingresos en este periodo.")

    # ---------- acciones ----------
    def _seleccionado(self) -> Optional[Tuple[str, int]]:
        sel = self.tree.selection()
        if not sel:
            messagebox.showinfo("Seleccione una factura", "Seleccione primero una línea de la lista.", parent=self)
            return None
        origen, i = sel[0].split(":")
        return origen, int(i)

    def _dialogo(self, **kw):
        return DialogoGasto(self, self.conn, self.get_carpeta_base(), on_guardado=self.recargar,
                            tabla="ingresos", **kw)

    def _subir_pdfs(self):
        rutas = filedialog.askopenfilenames(parent=self, title="Elegir facturas emitidas",
                                            filetypes=TIPOS_ARCHIVO)
        for n, ruta in enumerate(rutas, start=1):
            d = self._dialogo(archivo_inicial=Path(ruta))
            if len(rutas) > 1:
                d.title(f"Nuevo ingreso ({n} de {len(rutas)}) — {Path(ruta).name}")
            self.wait_window(d)

    def _nuevo(self):
        self._dialogo()

    def _editar(self):
        s = self._seleccionado()
        if not s:
            return
        origen, i = s
        if origen == "factura":
            messagebox.showinfo(
                "Factura del programa",
                "Esta factura se hizo con el programa y ya está emitida, así que no se puede cambiar aquí.\n"
                "Puede ver su PDF con «Ver archivo» o en la pestaña Facturas.", parent=self)
            return
        self._dialogo(gasto_id=i)

    def _borrar(self):
        s = self._seleccionado()
        if not s:
            return
        origen, i = s
        if origen == "factura":
            messagebox.showinfo("No se puede borrar",
                                "Las facturas emitidas con el programa no se pueden borrar.", parent=self)
            return
        g = get_gasto(self.conn, i, "ingresos")
        if not messagebox.askyesno(
            "Borrar ingreso",
            f"¿Borrar el ingreso de {g.proveedor} ({formato_fecha(g.fecha)}, {formato_moneda(g.total)})?\n\n"
            "Si tiene archivo, no se elimina: se mueve a la carpeta Ingresos\\Papelera.",
            icon="warning", parent=self):
            return
        try:
            delete_gasto(self.conn, i, self.get_carpeta_base(), "ingresos")
        except Exception as e:
            messagebox.showerror("Error", f"No se pudo borrar:\n{e}", parent=self)
        self.recargar()

    def _ver_archivo(self):
        s = self._seleccionado()
        if not s:
            return
        origen, i = s
        ruta = None
        if origen == "factura":
            fila = self.conn.execute("SELECT ruta_pdf FROM facturas WHERE id = ?", (i,)).fetchone()
            ruta = Path(fila[0]) if fila and fila[0] else None
        else:
            ruta = ruta_absoluta_archivo(self.get_carpeta_base(), get_gasto(self.conn, i, "ingresos").archivo)
        if ruta and ruta.exists():
            abrir_en_explorador(ruta)
        else:
            messagebox.showinfo("Sin archivo", "Esta factura no tiene archivo.", parent=self)
