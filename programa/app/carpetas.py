"""Módulo para la gestión y sanitización de carpetas de clientes en disco."""

import re
import unicodedata
from pathlib import Path
from typing import Optional, List


def normalizar_para_orden(texto: str) -> str:
    """Elimina tildes/diacríticos y pasa a minúsculas para ordenación alfabética natural.

    Por ejemplo: 'Álvarez' -> 'alvarez', que se ordenará con la 'A'.
    """
    if not texto:
        return ""
    sin_tildes = "".join(
        c for c in unicodedata.normalize("NFD", texto) if unicodedata.category(c) != "Mn"
    )
    return sin_tildes.casefold()


def limpiar_nombre_carpeta(nombre: str, fallback_id: Optional[int] = None) -> str:
    """Limpia el nombre de cliente para usarlo como carpeta en Windows:

    - Elimina caracteres prohibidos: \\ / : * ? " < > |
    - Elimina espacios y puntos al principio y final.
    - Colapsa espacios repetidos en uno solo.
    - Si el resultado queda vacío, usa 'Cliente_<id>' o 'Cliente'.
    """
    if not nombre:
        return f"Cliente_{fallback_id}" if fallback_id else "Cliente"

    # Eliminar caracteres no permitidos en sistemas de archivos (Windows)
    limpio = re.sub(r'[\\/:*?"<>|]', "", nombre)

    # Colapsar espacios múltiples
    limpio = re.sub(r"\s+", " ", limpio)

    # Quitar espacios y puntos al inicio y al final
    limpio = limpio.strip(". ")

    if not limpio:
        return f"Cliente_{fallback_id}" if fallback_id else "Cliente"

    return limpio


def asignar_nombre_carpeta(
    carpeta_base: Path,
    nombre_limpio: str,
    carpeta_actual: Optional[str] = None,
) -> str:
    """Determina un nombre de carpeta disponible en <carpeta_base>/Clientes/.

    Si ya existe una carpeta con ese nombre (y no es la actual del cliente),
    añade sufijos: ' (2)', ' (3)'...
    """
    clientes_dir = carpeta_base / "Clientes"
    clientes_dir.mkdir(parents=True, exist_ok=True)

    if carpeta_actual and nombre_limpio == carpeta_actual:
        return nombre_limpio

    candidato = nombre_limpio
    contador = 2
    while (clientes_dir / candidato).exists():
        if carpeta_actual and candidato == carpeta_actual:
            return candidato
        candidato = f"{nombre_limpio} ({contador})"
        contador += 1

    return candidato


def crear_carpeta_cliente(carpeta_base: Path, nombre_carpeta: str) -> Path:
    """Crea la carpeta <carpeta_base>/Clientes/<nombre_carpeta>/ si no existe."""
    dir_path = carpeta_base / "Clientes" / nombre_carpeta
    dir_path.mkdir(parents=True, exist_ok=True)
    return dir_path


def renombrar_carpeta_cliente(
    carpeta_base: Path, carpeta_anterior: str, carpeta_nueva: str
) -> bool:
    """Renombra una carpeta de cliente en disco si ha cambiado de nombre.

    Devuelve True si se renombró o se creó, False si hubo error.
    """
    if not carpeta_anterior or not carpeta_nueva:
        return False

    clientes_dir = carpeta_base / "Clientes"
    dir_antiguo = clientes_dir / carpeta_anterior
    dir_nuevo = clientes_dir / carpeta_nueva

    if dir_antiguo == dir_nuevo:
        dir_nuevo.mkdir(parents=True, exist_ok=True)
        return True

    if dir_antiguo.exists() and dir_antiguo.is_dir():
        try:
            dir_antiguo.rename(dir_nuevo)
            return True
        except Exception:
            # Si falla el renombrado atómico, asegurar que al menos la nueva carpeta existe
            dir_nuevo.mkdir(parents=True, exist_ok=True)
            return False
    else:
        dir_nuevo.mkdir(parents=True, exist_ok=True)
        return True


def borrar_carpeta_cliente_si_vacia(carpeta_base: Path, nombre_carpeta: str) -> bool:
    """Borra la carpeta del cliente en disco únicamente si existe y está vacía.

    Devuelve True si se borró, False en caso contrario.
    """
    if not nombre_carpeta:
        return False

    dir_path = carpeta_base / "Clientes" / nombre_carpeta
    if dir_path.exists() and dir_path.is_dir():
        try:
            # Comprobar si hay algún archivo o subdirectorio
            if not any(dir_path.iterdir()):
                dir_path.rmdir()
                return True
        except Exception:
            return False
    return False

