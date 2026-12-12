"""Crea un acceso directo en el Escritorio de Windows para abrir el programa de Facturación."""

import os
import sys
import base64
import subprocess
from pathlib import Path


def crear_acceso_directo_escritorio():
    directorio_app = Path(__file__).resolve().parent
    script_main = directorio_app / "main.py"

    # Buscar pythonw.exe (para ejecutar sin ventana de consola negra)
    python_dir = Path(sys.executable).parent
    pythonw = python_dir / "pythonw.exe"
    ejecutable = pythonw if pythonw.exists() else Path(sys.executable)

    # Ruta del escritorio del usuario
    escritorio = Path.home() / "Desktop"
    if not escritorio.exists():
        escritorio = Path(os.environ.get("USERPROFILE", "")) / "Desktop"

    ruta_acceso_directo = escritorio / "Facturación.lnk"

    # Usamos PowerShell con -EncodedCommand (UTF-16LE Base64) para evitar problemas con acentos (Ó, tildes, etc.)
    ps_script = f"""
$WshShell = New-Object -ComObject WScript.Shell
$Shortcut = $WshShell.CreateShortcut('{ruta_acceso_directo}')
$Shortcut.TargetPath = '{ejecutable}'
$Shortcut.Arguments = '"{script_main}"'
$Shortcut.WorkingDirectory = '{directorio_app}'
$Shortcut.Description = 'Programa de Facturación'
$Shortcut.IconLocation = '{ejecutable},0'
$Shortcut.Save()
"""
    encoded_bytes = base64.b64encode(ps_script.encode("utf-16le")).decode("ascii")

    try:
        subprocess.run(["powershell", "-NoProfile", "-EncodedCommand", encoded_bytes], check=True)
        print(f"Acceso directo creado con éxito en: {ruta_acceso_directo}")
        return True
    except Exception as e:
        print(f"Error al crear el acceso directo: {e}")
        return False


if __name__ == "__main__":
    crear_acceso_directo_escritorio()
