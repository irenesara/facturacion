"""Módulo de numeración correlativa y validación de fechas no decrecientes."""

import re
from typing import List, Tuple, Optional
from app.calculos import parse_fecha, formato_fecha


def calcular_siguiente_numero_memoria(
    facturas_año: List[Tuple[str, str]], fecha_emision_iso: str
) -> str:
    """Calcula el siguiente número de factura dado un listado de (numero, fecha_iso)

    de facturas emitidas del mismo año.
    Lanza ValueError si la fecha de emisión es anterior a la de la última factura emitida.
    """
    año = fecha_emision_iso.split("-")[0]

    # Filtrar solo facturas válidas del año con formato AAAA-NNNN
    patron = re.compile(rf"^{año}-(\d{{4}})$")
    facturas_validas = []

    for num, f_iso in facturas_año:
        if num and patron.match(num):
            m = patron.match(num)
            secuencia = int(m.group(1))
            facturas_validas.append((secuencia, num, f_iso))

    if not facturas_validas:
        return f"{año}-0001"

    # Ordenar por secuencia
    facturas_validas.sort(key=lambda x: x[0])
    ultimo_sec, ultimo_num, ultima_fecha = facturas_validas[-1]

    # Regla: Las fechas de las facturas emitidas de un mismo año deben ser no decrecientes
    if fecha_emision_iso < ultima_fecha:
        raise ValueError(
            f"La fecha de la factura ({formato_fecha(fecha_emision_iso)}) no puede ser anterior "
            f"a la de la última factura emitida del año {año} ({formato_fecha(ultima_fecha)}, {ultimo_num})."
        )

    siguiente_sec = ultimo_sec + 1
    return f"{año}-{siguiente_sec:04d}"


def obtener_siguiente_numero(conn, fecha_emision: str) -> str:
    """Consulta la base de datos y calcula el siguiente número de factura para la fecha dada."""
    fecha_iso = parse_fecha(fecha_emision)
    año = fecha_iso.split("-")[0]

    cursor = conn.cursor()
    cursor.execute(
        """
        SELECT numero, fecha 
        FROM facturas 
        WHERE estado IN ('emitida', 'cobrada') 
          AND numero LIKE ?
        ORDER BY numero ASC
        """,
        (f"{año}-%",),
    )
    filas = cursor.fetchall()
    return calcular_siguiente_numero_memoria(filas, fecha_iso)



# ==========================================================
# NUMERACIÓN EDITABLE (sugerencia + validación de número manual)
# ==========================================================

_PATRON_NUMERO_FINAL = re.compile(r"^(.*?)(\d+)(\D*)$")


def _incrementar_numero(numero: str) -> Optional[str]:
    """Suma 1 a la última cifra de un número de factura respetando su formato.

    Ejemplos: '2026-0041' -> '2026-0042', 'F-099' -> 'F-100', '2026/7' -> '2026/8'.
    Devuelve None si el número no contiene cifras.
    """
    m = _PATRON_NUMERO_FINAL.match(numero.strip())
    if not m:
        return None
    prefijo, cifras, sufijo = m.groups()
    nuevo = str(int(cifras) + 1).zfill(len(cifras))
    return f"{prefijo}{nuevo}{sufijo}"


def sugerir_siguiente_numero(conn, fecha_emision: str) -> str:
    """Propone el siguiente número de factura para el año de la fecha indicada.

    Toma la factura emitida/cobrada de ese año con el número final más alto
    (sea cual sea su formato) y le suma 1. Si no hay ninguna, propone AAAA-0001.
    No lanza errores por fechas: solo sugiere.
    """
    try:
        fecha_iso = parse_fecha(fecha_emision)
    except ValueError:
        from datetime import date
        fecha_iso = date.today().isoformat()
    año = fecha_iso.split("-")[0]

    cursor = conn.cursor()
    cursor.execute(
        """
        SELECT numero FROM facturas
        WHERE estado IN ('emitida', 'cobrada')
          AND numero IS NOT NULL AND numero != ''
          AND fecha LIKE ?
        """,
        (f"{año}-%",),
    )
    mejor_valor = -1
    mejor_numero = None
    for (num,) in cursor.fetchall():
        m = _PATRON_NUMERO_FINAL.match(num.strip())
        if m and int(m.group(2)) > mejor_valor:
            mejor_valor = int(m.group(2))
            mejor_numero = num

    if mejor_numero:
        siguiente = _incrementar_numero(mejor_numero)
        if siguiente:
            return siguiente
    return f"{año}-0001"


def validar_numero_manual(conn, numero: str, factura_id: Optional[int] = None) -> str:
    """Comprueba que el número escrito a mano es usable y lo devuelve limpio.

    Lanza ValueError si está vacío o si ya lo tiene otra factura.
    """
    numero = (numero or "").strip()
    if not numero:
        raise ValueError("El número de factura no puede estar vacío.")
    if any(c in numero for c in "<>&"):
        raise ValueError("El número de factura no puede contener los caracteres < > &.")

    cursor = conn.cursor()
    cursor.execute(
        "SELECT id, fecha FROM facturas WHERE LOWER(numero) = LOWER(?) AND id != ?",
        (numero, factura_id or -1),
    )
    fila = cursor.fetchone()
    if fila:
        raise ValueError(
            f"Ya existe una factura con el número {numero} "
            f"(fecha {formato_fecha(fila[1])}). Elija otro número."
        )
    return numero


def ultima_factura_posterior(conn, fecha_emision_iso: str) -> Optional[Tuple[str, str]]:
    """Si ya hay facturas emitidas del mismo año con fecha posterior, devuelve
    (numero, fecha_iso) de la más reciente. Sirve para avisar, no para bloquear.
    """
    año = fecha_emision_iso.split("-")[0]
    cursor = conn.cursor()
    cursor.execute(
        """
        SELECT numero, fecha FROM facturas
        WHERE estado IN ('emitida', 'cobrada')
          AND fecha LIKE ? AND fecha > ?
        ORDER BY fecha DESC, id DESC LIMIT 1
        """,
        (f"{año}-%", fecha_emision_iso),
    )
    fila = cursor.fetchone()
    return (fila[0], fila[1]) if fila else None
