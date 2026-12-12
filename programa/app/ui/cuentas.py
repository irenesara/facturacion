"""Pestaña Cuentas: hoja de ingresos y gastos por mes y trimestre."""

from datetime import datetime
from pathlib import Path
from typing import Callable
import tkinter as tk
from tkinter import ttk, messagebox

from app.calculos import formato_moneda
from app.gastos import get_cuentas_año, get_años_con_datos, exportar_cuentas_csv, MESES
from app.ui.clientes import abrir_en_explorador

COLUMNAS = [
    ("ingresos", "Ingresos (base)", 110),
    ("iva_repercutido", "IVA cobrado", 95),
    ("gastos", "Gastos (base)", 105),
    ("iva_soportado", "IVA pagado", 95),
    ("resultado", "Beneficio", 105),
    ("iva_a_pagar", "IVA a ingresar", 105),
    ("retenciones_soportadas", "Retenciones IRPF", 110),
]


class PestanaCuentas(ttk.Frame):
    def __init__(self, parent, conn, get_carpeta_base_cb: Callable[[], Path]):
        super().__init__(parent, padding="12 10 12 10")
        self.conn = conn
        self.get_carpeta_base = get_carpeta_base_cb
        self._crear_widgets()
        self.recargar()

    def _crear_widgets(self):
        fs = ttk.Frame(self)
        fs.pack(fill=tk.X, pady=(0, 8))
        ttk.Label(fs, text="Año:", font=("Helvetica", 10, "bold")).pack(side=tk.LEFT)
        self.var_año = tk.StringVar(value=str(datetime.now().year))
        self.cb_año = ttk.Combobox(fs, textvariable=self.var_año, width=7, state="readonly")
        self.cb_año.pack(side=tk.LEFT, padx=(4, 16))
        self.cb_año.bind("<<ComboboxSelected>>", lambda _: self.recargar())
        ttk.Button(fs, text="📊 Exportar a Excel", command=self._exportar).pack(side=tk.RIGHT)

        # Resumen del año (tarjetas)
        self.frame_tarjetas = ttk.Frame(self)
        self.frame_tarjetas.pack(fill=tk.X, pady=(0, 8))
        self.tarjetas = {}
        for clave, titulo in [("ingresos", "Ingresos"), ("gastos", "Gastos"),
                              ("resultado", "Beneficio"), ("iva_a_pagar", "IVA a ingresar")]:
            f = ttk.LabelFrame(self.frame_tarjetas, text=f" {titulo} ", padding="10 4 10 6")
            f.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(0, 8))
            lbl = ttk.Label(f, text="", font=("Helvetica", 14, "bold"))
            lbl.pack(anchor=tk.W)
            self.tarjetas[clave] = lbl

        # Tabla por meses
        cont = ttk.Frame(self)
        cont.pack(fill=tk.BOTH, expand=True)
        cols = ["periodo"] + [c[0] for c in COLUMNAS]
        self.tree = ttk.Treeview(cont, columns=cols, show="headings", height=18)
        self.tree.heading("periodo", text="Periodo")
        self.tree.column("periodo", width=110, anchor=tk.W)
        for k, t, w in COLUMNAS:
            self.tree.heading(k, text=t)
            self.tree.column(k, width=w, anchor=tk.E)
        self.tree.tag_configure("trim", background="#E2E8F0", font=("Helvetica", 9, "bold"))
        self.tree.tag_configure("total", background="#1A365D", foreground="white",
                                font=("Helvetica", 10, "bold"))
        sb = ttk.Scrollbar(cont, orient=tk.VERTICAL, command=self.tree.yview)
        self.tree.configure(yscrollcommand=sb.set)
        self.tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        sb.pack(side=tk.RIGHT, fill=tk.Y)

        # Gastos por categoría
        fc = ttk.LabelFrame(self, text=" Gastos por categoría ", padding="8 4 8 6")
        fc.pack(fill=tk.X, pady=(8, 0))
        self.lbl_categorias = ttk.Label(fc, text="", justify=tk.LEFT)
        self.lbl_categorias.pack(anchor=tk.W)

        ttk.Label(
            self,
            text="Ingresos y gastos sin IVA. Cuentan las facturas emitidas y cobradas (no los borradores). "
                 "«IVA a ingresar» es orientativo (IVA cobrado − IVA pagado); confírmalo con tu gestoría.",
            foreground="#718096", font=("Helvetica", 8), wraplength=900, justify=tk.LEFT,
        ).pack(anchor=tk.W, pady=(6, 0))

    def recargar(self):
        años = [str(a) for a in get_años_con_datos(self.conn)]
        self.cb_año.config(values=años)
        if self.var_año.get() not in años:
            self.var_año.set(años[0])
        datos = get_cuentas_año(self.conn, int(self.var_año.get()))

        self.tree.delete(*self.tree.get_children())

        def fila(nombre, d, tag=()):
            self.tree.insert("", tk.END, values=[nombre] + [formato_moneda(d[k]) for k, _, _ in COLUMNAS], tags=tag)

        for t in range(1, 5):
            for m in range(t * 3 - 2, t * 3 + 1):
                fila(MESES[m - 1], datos["meses"][m])
            fila(f"Trimestre {t}", datos["trimestres"][t], ("trim",))
        fila(f"TOTAL {datos['año']}", datos["total"], ("total",))

        tot = datos["total"]
        for k, lbl in self.tarjetas.items():
            color = "#1A365D"
            if k == "resultado":
                color = "#2F855A" if tot[k] >= 0 else "#C53030"
            lbl.config(text=formato_moneda(tot[k]), foreground=color)

        if datos["categorias"]:
            partes = [f"{c}: {formato_moneda(v)}" for c, v in datos["categorias"]]
            self.lbl_categorias.config(text="   ·   ".join(partes))
        else:
            self.lbl_categorias.config(text="Todavía no hay gastos este año.")

    def _exportar(self):
        año = int(self.var_año.get())
        destino = self.get_carpeta_base() / "Cuentas" / f"Cuentas_{año}.csv"
        try:
            exportar_cuentas_csv(self.conn, año, destino)
        except PermissionError:
            messagebox.showerror(
                "Archivo abierto",
                f"No se pudo guardar porque el archivo está abierto en Excel:\n{destino}\n\nCiérrelo y vuelva a intentarlo.",
                parent=self,
            )
            return
        except Exception as e:
            messagebox.showerror("Error", f"No se pudo exportar:\n{e}", parent=self)
            return
        if messagebox.askyesno("Exportado", f"Hoja de cuentas guardada en:\n{destino}\n\n¿Abrirla ahora?", parent=self):
            abrir_en_explorador(destino)
