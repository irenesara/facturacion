#!/usr/bin/env python3
"""Punto de entrada principal para el programa de facturación."""

import sys
from pathlib import Path

# Asegurar que el directorio raíz de la aplicación esté en sys.path
CARPETA_RAIZ = (
    Path(sys.executable).resolve().parent
    if getattr(sys, "frozen", False)
    else Path(__file__).resolve().parent
)
if str(CARPETA_RAIZ) not in sys.path:
    sys.path.insert(0, str(CARPETA_RAIZ))

from app.db import get_connection
from app.config import get_carpeta_base
from app.ui.ventana_principal import ejecutar_aplicacion


def main():
    # Inicializar carpeta base y base de datos SQLite si aún no existen
    carpeta_base = get_carpeta_base()
    carpeta_base.mkdir(parents=True, exist_ok=True)
    (carpeta_base / "Clientes").mkdir(parents=True, exist_ok=True)

    # Inicializar base de datos
    conn = get_connection()
    conn.close()

    # Abrir la ventana principal de la aplicación
    ejecutar_aplicacion()


if __name__ == "__main__":
    try:
        main()
    except Exception:
        # pythonw no muestra errores: los guardamos en errores.log y avisamos
        import traceback
        from datetime import datetime
        detalle = traceback.format_exc()
        try:
            try:
                from app.config import carpeta_config
                ruta_log = carpeta_config() / "errores.log"
            except Exception:
                ruta_log = CARPETA_RAIZ / "errores.log"
            with open(ruta_log, "a", encoding="utf-8") as fh:
                fh.write(f"\n===== {datetime.now():%d/%m/%Y %H:%M:%S} =====\n{detalle}")
        except Exception:
            pass
        try:
            import tkinter as tk
            from tkinter import messagebox
            r = tk.Tk()
            r.withdraw()
            messagebox.showerror(
                "Error al abrir Facturación",
                "El programa no ha podido arrancar.\n\n"
                + detalle[-900:]
                + "\n\nEl detalle se ha guardado en errores.log, en la carpeta de configuración del programa.",
            )
            r.destroy()
        except Exception:
            pass

