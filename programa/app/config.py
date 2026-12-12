"""Gestión de la configuración de la aplicación (ruta base por defecto y persistencia)."""

import json
import sys
from pathlib import Path


def carpeta_programa() -> Path:
    """Carpeta del programa: la del .exe si está empaquetado, o la del código fuente."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


def carpeta_config() -> Path:
    """Dónde se guardan config.json y errores.log.

    - Programa sin empaquetar: en la carpeta del programa (como siempre).
    - Empaquetado (.exe / .app): en la carpeta de configuración del usuario, porque
      la carpeta del ejecutable puede no admitir escritura (Program Files, Mac).
    """
    if not getattr(sys, "frozen", False):
        return carpeta_programa()
    import os
    if sys.platform == "darwin":
        base = Path.home() / "Library" / "Application Support" / "Facturacion"
    elif sys.platform.startswith("win"):
        base = Path(os.environ.get("APPDATA") or Path.home()) / "Facturacion"
    else:
        base = Path.home() / ".config" / "facturacion"
    try:
        base.mkdir(parents=True, exist_ok=True)
    except Exception:
        return carpeta_programa()
    return base


CONFIG_FILE = carpeta_config() / "config.json"


def get_default_carpeta_base() -> Path:
    """Devuelve la ruta por defecto: Documentos/Facturación."""
    docs = Path.home() / "Documents"
    if not docs.exists():
        # En caso de sistemas en español donde la carpeta física fuera Documentos
        docs_es = Path.home() / "Documentos"
        if docs_es.exists():
            docs = docs_es
        else:
            docs.mkdir(parents=True, exist_ok=True)
    return docs / "Facturación"


def get_carpeta_base() -> Path:
    """Lee la carpeta_base configurada o devuelve la ruta por defecto."""
    if CONFIG_FILE.exists():
        try:
            data = json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
            ruta = data.get("carpeta_base")
            if ruta and Path(ruta).is_absolute():
                return Path(ruta)
        except Exception:
            pass

    return get_default_carpeta_base()


def set_carpeta_base(nueva_ruta: Path) -> None:
    """Guarda la nueva carpeta base en config.json."""
    data = {}
    if CONFIG_FILE.exists():
        try:
            data = json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
        except Exception:
            data = {}

    data["carpeta_base"] = str(nueva_ruta.resolve())
    CONFIG_FILE.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")

