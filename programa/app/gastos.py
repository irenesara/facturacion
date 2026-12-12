"""Gastos (facturas recibidas) y hoja de cuentas de ingresos y gastos."""

import re
import shutil
import sqlite3
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from pathlib import Path
from typing import List, Optional, Dict, Any

from app.calculos import redondear, parse_fecha

CATEGORIAS_BASE = [
    "Material de pintura",
    "Marcos y enmarcado",
    "Publicidad",
    "Web y dominio",
    "Envíos y mensajería",
    "Suministros (luz, internet, teléfono)",
    "Cuota de autónomos",
    "Gestoría y asesoría",
    "Formación",
    "Transporte y desplazamientos",
    "Equipos y herramientas",
    "Otros",
]

MESES = [
    "Enero", "Febrero", "Marzo", "Abril", "Mayo", "Junio",
    "Julio", "Agosto", "Septiembre", "Octubre", "Noviembre", "Diciembre",
]


@dataclass
class Gasto:
    id: Optional[int] = None
    fecha: str = ""  # YYYY-MM-DD
    proveedor: str = ""
    nif_proveedor: str = ""
    numero_factura: str = ""
    concepto: str = ""
    categoria: str = "Otros"
    base: Decimal = Decimal("0.00")
    tipo_iva: Decimal = Decimal("21")
    iva: Decimal = Decimal("0.00")
    porcentaje_retencion: Decimal = Decimal("0")
    retencion: Decimal = Decimal("0.00")
    total: Decimal = Decimal("0.00")
    archivo: str = ""  # ruta relativa a la carpeta base (Gastos/AAAA/xxx.pdf)
    notas: str = ""
    creado_en: str = ""


TABLAS = {"gastos": "Gastos", "ingresos": "Ingresos"}  # tabla -> carpeta de archivos


def _t(tabla: str) -> str:
    if tabla not in TABLAS:
        raise ValueError(f"Tabla no válida: {tabla}")
    return tabla


def init_tabla_gastos(conn: sqlite3.Connection) -> None:
    for tabla in TABLAS:
        _crear_tabla(conn, tabla)


def _crear_tabla(conn: sqlite3.Connection, tabla: str) -> None:
    with conn:
        conn.execute(
            f"""
            CREATE TABLE IF NOT EXISTS {_t(tabla)} (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                fecha TEXT NOT NULL,
                proveedor TEXT NOT NULL,
                nif_proveedor TEXT,
                numero_factura TEXT,
                concepto TEXT,
                categoria TEXT,
                base TEXT NOT NULL DEFAULT '0.00',
                tipo_iva TEXT NOT NULL DEFAULT '21',
                iva TEXT NOT NULL DEFAULT '0.00',
                porcentaje_retencion TEXT NOT NULL DEFAULT '0',
                retencion TEXT NOT NULL DEFAULT '0.00',
                total TEXT NOT NULL DEFAULT '0.00',
                archivo TEXT,
                notas TEXT,
                creado_en TEXT
            );
            """
        )


# ----------------------------------------------------------
# Cálculos
# ----------------------------------------------------------

def calcular_importes(base: Decimal, tipo_iva: Decimal, porcentaje_retencion: Decimal):
    """Devuelve (iva, retencion, total) a partir de la base."""
    base = redondear(base)
    iva = redondear(base * tipo_iva / Decimal("100"))
    ret = redondear(base * porcentaje_retencion / Decimal("100"))
    return iva, ret, redondear(base + iva - ret)


def base_desde_total(total: Decimal, tipo_iva: Decimal, porcentaje_retencion: Decimal) -> Decimal:
    """Calcula la base cuando solo se conoce el total pagado (lo típico de un ticket)."""
    divisor = Decimal("1") + (tipo_iva - porcentaje_retencion) / Decimal("100")
    if divisor <= 0:
        raise ValueError("Los porcentajes no permiten calcular la base.")
    return redondear(Decimal(total) / divisor)


# ----------------------------------------------------------
# Archivos adjuntos
# ----------------------------------------------------------

def _limpiar(texto: str, maximo: int = 40) -> str:
    texto = re.sub(r'[\\/:*?"<>|\r\n\t]', " ", texto or "")
    texto = re.sub(r"\s+", " ", texto).strip().strip(".")
    return texto[:maximo].strip()


def guardar_archivo_gasto(origen: Path, carpeta_base: Path, gasto: Gasto, tabla: str = "gastos") -> str:
    """Copia el archivo de la factura de gasto a <base>/Gastos/<año>/ y devuelve la ruta relativa.

    Nunca sobrescribe: si el nombre existe, añade (2), (3)...
    """
    origen = Path(origen)
    if not origen.is_file():
        raise ValueError(f"No se encuentra el archivo:\n{origen}")
    año = (gasto.fecha or datetime.now().strftime("%Y-%m-%d"))[:4]
    destino_dir = carpeta_base / TABLAS[_t(tabla)] / año
    destino_dir.mkdir(parents=True, exist_ok=True)

    partes = [gasto.fecha or año, _limpiar(gasto.proveedor) or "Proveedor"]
    if gasto.numero_factura:
        partes.append(_limpiar(gasto.numero_factura, 25))
    nombre = "_".join(partes)
    ext = origen.suffix.lower()

    destino = destino_dir / f"{nombre}{ext}"
    n = 2
    while destino.exists():
        destino = destino_dir / f"{nombre} ({n}){ext}"
        n += 1
    shutil.copy2(origen, destino)
    return destino.relative_to(carpeta_base).as_posix()


def ruta_absoluta_archivo(carpeta_base: Path, relativa: str) -> Optional[Path]:
    if not relativa:
        return None
    p = Path(relativa)
    return p if p.is_absolute() else carpeta_base / p


# ----------------------------------------------------------
# Base de datos
# ----------------------------------------------------------

def _fila_a_gasto(f) -> Gasto:
    return Gasto(
        id=f["id"],
        fecha=f["fecha"],
        proveedor=f["proveedor"] or "",
        nif_proveedor=f["nif_proveedor"] or "",
        numero_factura=f["numero_factura"] or "",
        concepto=f["concepto"] or "",
        categoria=f["categoria"] or "Otros",
        base=Decimal(f["base"] or "0"),
        tipo_iva=Decimal(f["tipo_iva"] or "0"),
        iva=Decimal(f["iva"] or "0"),
        porcentaje_retencion=Decimal(f["porcentaje_retencion"] or "0"),
        retencion=Decimal(f["retencion"] or "0"),
        total=Decimal(f["total"] or "0"),
        archivo=f["archivo"] or "",
        notas=f["notas"] or "",
        creado_en=f["creado_en"] or "",
    )


def get_gastos(
    conn: sqlite3.Connection,
    año: Optional[int] = None,
    trimestre: Optional[int] = None,
    categoria: Optional[str] = None,
    texto: str = "",
    tabla: str = "gastos",
) -> List[Gasto]:
    query = f"SELECT * FROM {_t(tabla)} WHERE 1=1"
    params: List[Any] = []
    if año:
        query += " AND substr(fecha, 1, 4) = ?"
        params.append(str(año))
        if trimestre:
            m1 = (trimestre - 1) * 3 + 1
            query += " AND CAST(substr(fecha, 6, 2) AS INTEGER) BETWEEN ? AND ?"
            params.extend([m1, m1 + 2])
    if categoria:
        query += " AND categoria = ?"
        params.append(categoria)
    if texto and texto.strip():
        t = f"%{texto.strip()}%"
        query += " AND (proveedor LIKE ? OR concepto LIKE ? OR numero_factura LIKE ? OR nif_proveedor LIKE ?)"
        params.extend([t, t, t, t])
    query += " ORDER BY fecha DESC, id DESC"
    cur = conn.cursor()
    cur.execute(query, params)
    return [_fila_a_gasto(f) for f in cur.fetchall()]


def get_gasto(conn: sqlite3.Connection, gasto_id: int, tabla: str = "gastos") -> Optional[Gasto]:
    cur = conn.cursor()
    cur.execute(f"SELECT * FROM {_t(tabla)} WHERE id = ?", (gasto_id,))
    f = cur.fetchone()
    return _fila_a_gasto(f) if f else None


def save_gasto(conn: sqlite3.Connection, g: Gasto, tabla: str = "gastos") -> int:
    if not g.proveedor.strip():
        raise ValueError("El cliente es obligatorio." if tabla == "ingresos" else "El proveedor es obligatorio.")
    g.fecha = parse_fecha(g.fecha)
    if g.base < 0:
        raise ValueError("La base no puede ser negativa.")
    valores = (
        g.fecha, g.proveedor.strip(), g.nif_proveedor.strip(), g.numero_factura.strip(),
        g.concepto.strip(), (g.categoria or "Otros").strip(),
        str(redondear(g.base)), str(g.tipo_iva), str(redondear(g.iva)),
        str(g.porcentaje_retencion), str(redondear(g.retencion)), str(redondear(g.total)),
        g.archivo or "", g.notas.strip(),
    )
    with conn:
        cur = conn.cursor()
        if g.id:
            cur.execute(
                f"""
                UPDATE {_t(tabla)} SET fecha=?, proveedor=?, nif_proveedor=?, numero_factura=?,
                    concepto=?, categoria=?, base=?, tipo_iva=?, iva=?,
                    porcentaje_retencion=?, retencion=?, total=?, archivo=?, notas=?
                WHERE id=?
                """,
                valores + (g.id,),
            )
            return g.id
        g.creado_en = datetime.now().isoformat(timespec="seconds")
        cur.execute(
            f"""
            INSERT INTO {_t(tabla)} (fecha, proveedor, nif_proveedor, numero_factura, concepto,
                categoria, base, tipo_iva, iva, porcentaje_retencion, retencion, total,
                archivo, notas, creado_en)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            valores + (g.creado_en,),
        )
        g.id = cur.lastrowid
        return g.id


def delete_gasto(conn: sqlite3.Connection, gasto_id: int, carpeta_base: Path, tabla: str = "gastos") -> None:
    """Borra el gasto/ingreso. Su archivo no se elimina: se mueve a <Gastos|Ingresos>/Papelera."""
    g = get_gasto(conn, gasto_id, tabla)
    if not g:
        return
    ruta = ruta_absoluta_archivo(carpeta_base, g.archivo)
    if ruta and ruta.exists():
        papelera = carpeta_base / TABLAS[_t(tabla)] / "Papelera"
        papelera.mkdir(parents=True, exist_ok=True)
        destino = papelera / ruta.name
        n = 2
        while destino.exists():
            destino = papelera / f"{ruta.stem} ({n}){ruta.suffix}"
            n += 1
        shutil.move(str(ruta), str(destino))
    with conn:
        conn.execute(f"DELETE FROM {_t(tabla)} WHERE id = ?", (gasto_id,))


def get_categorias(conn: sqlite3.Connection) -> List[str]:
    cur = conn.cursor()
    cur.execute("SELECT DISTINCT categoria FROM gastos WHERE categoria IS NOT NULL AND categoria != ''")
    usadas = [f[0] for f in cur.fetchall()]
    resto = sorted(c for c in usadas if c not in CATEGORIAS_BASE)
    return CATEGORIAS_BASE[:-1] + resto + ["Otros"]


def buscar_proveedor(conn: sqlite3.Connection, nombre: str, tabla: str = "gastos") -> Optional[Dict[str, str]]:
    """Datos del último gasto de ese proveedor, para rellenar NIF, categoría e IVA."""
    cur = conn.cursor()
    cur.execute(
        f"SELECT nif_proveedor, categoria, tipo_iva, porcentaje_retencion FROM {_t(tabla)} "
        "WHERE LOWER(proveedor) = LOWER(?) ORDER BY fecha DESC, id DESC LIMIT 1",
        (nombre.strip(),),
    )
    f = cur.fetchone()
    if not f:
        return None
    return {"nif": f[0] or "", "categoria": f[1] or "", "tipo_iva": f[2], "retencion": f[3]}


def get_proveedores(conn: sqlite3.Connection, tabla: str = "gastos") -> List[str]:
    cur = conn.cursor()
    cur.execute(f"SELECT proveedor, COUNT(*) n FROM {_t(tabla)} GROUP BY LOWER(proveedor) ORDER BY n DESC, proveedor")
    return [f[0] for f in cur.fetchall()]


def get_años_con_datos(conn: sqlite3.Connection) -> List[int]:
    cur = conn.cursor()
    cur.execute(
        """
        SELECT DISTINCT substr(fecha,1,4) FROM facturas WHERE estado IN ('emitida','cobrada')
        UNION SELECT DISTINCT substr(fecha,1,4) FROM gastos
        UNION SELECT DISTINCT substr(fecha,1,4) FROM ingresos
        """
    )
    años = {int(f[0]) for f in cur.fetchall() if f[0] and f[0].isdigit()}
    años.add(datetime.now().year)
    return sorted(años, reverse=True)


# ----------------------------------------------------------
# Hoja de cuentas
# ----------------------------------------------------------

CAMPOS_CUENTA = [
    "ingresos", "iva_repercutido", "retenciones_soportadas",
    "gastos", "iva_soportado", "retenciones_practicadas",
    "resultado", "iva_a_pagar",
]


def _vacio() -> Dict[str, Decimal]:
    return {c: Decimal("0.00") for c in CAMPOS_CUENTA}


def get_cuentas_año(conn: sqlite3.Connection, año: int) -> Dict[str, Any]:
    """Ingresos (facturas emitidas/cobradas) y gastos de un año, por mes, trimestre y categoría.

    - ingresos / gastos: bases imponibles (sin IVA).
    - resultado = ingresos - gastos (beneficio antes de impuestos).
    - iva_a_pagar = IVA repercutido - IVA soportado (orientativo, modelo 303).
    """
    meses = {m: _vacio() for m in range(1, 13)}
    cur = conn.cursor()
    cur.execute(
        """
        SELECT fecha, base_total, iva_total, retencion_total FROM facturas
        WHERE estado IN ('emitida','cobrada') AND substr(fecha,1,4) = ?
        """,
        (str(año),),
    )
    for f in cur.fetchall():
        m = meses[int(f[0][5:7])]
        m["ingresos"] += Decimal(f[1] or "0")
        m["iva_repercutido"] += Decimal(f[2] or "0")
        m["retenciones_soportadas"] += Decimal(f[3] or "0")

    for i in get_gastos(conn, año=año, tabla="ingresos"):
        m = meses[int(i.fecha[5:7])]
        m["ingresos"] += i.base
        m["iva_repercutido"] += i.iva
        m["retenciones_soportadas"] += i.retencion

    por_categoria: Dict[str, Decimal] = {}
    for g in get_gastos(conn, año=año):
        m = meses[int(g.fecha[5:7])]
        m["gastos"] += g.base
        m["iva_soportado"] += g.iva
        m["retenciones_practicadas"] += g.retencion
        por_categoria[g.categoria] = por_categoria.get(g.categoria, Decimal("0")) + g.base

    def cerrar(d):
        d["resultado"] = d["ingresos"] - d["gastos"]
        d["iva_a_pagar"] = d["iva_repercutido"] - d["iva_soportado"]
        for k in d:
            d[k] = redondear(d[k])
        return d

    for d in meses.values():
        cerrar(d)

    trimestres = {}
    for t in range(1, 5):
        d = _vacio()
        for m in range(t * 3 - 2, t * 3 + 1):
            for k in ("ingresos", "iva_repercutido", "retenciones_soportadas",
                      "gastos", "iva_soportado", "retenciones_practicadas"):
                d[k] += meses[m][k]
        trimestres[t] = cerrar(d)

    total = _vacio()
    for d in trimestres.values():
        for k in ("ingresos", "iva_repercutido", "retenciones_soportadas",
                  "gastos", "iva_soportado", "retenciones_practicadas"):
            total[k] += d[k]
    cerrar(total)

    categorias = sorted(
        ((c, redondear(v)) for c, v in por_categoria.items()), key=lambda x: -x[1]
    )
    return {"año": año, "meses": meses, "trimestres": trimestres, "total": total,
            "categorias": categorias}


def _num_es(d: Decimal) -> str:
    return f"{redondear(d):.2f}".replace(".", ",")


def exportar_cuentas_csv(conn: sqlite3.Connection, año: int, destino: Path) -> Path:
    """Crea un CSV que Excel abre directamente (separador ';', decimales con coma)."""
    import csv

    datos = get_cuentas_año(conn, año)
    destino.parent.mkdir(parents=True, exist_ok=True)
    cab = ["Periodo", "Ingresos (base)", "IVA repercutido", "Retenciones que me practican",
           "Gastos (base)", "IVA soportado", "Retenciones que practico",
           "Resultado (ingresos - gastos)", "IVA a pagar (orientativo)"]
    with open(destino, "w", newline="", encoding="utf-8-sig") as fh:
        w = csv.writer(fh, delimiter=";")
        w.writerow([f"CUENTAS {año}"])
        w.writerow(cab)
        for t in range(1, 5):
            for m in range(t * 3 - 2, t * 3 + 1):
                d = datos["meses"][m]
                w.writerow([MESES[m - 1]] + [_num_es(d[c]) for c in CAMPOS_CUENTA])
            d = datos["trimestres"][t]
            w.writerow([f"TOTAL T{t}"] + [_num_es(d[c]) for c in CAMPOS_CUENTA])
        w.writerow([f"TOTAL {año}"] + [_num_es(datos["total"][c]) for c in CAMPOS_CUENTA])
        w.writerow([])
        w.writerow(["GASTOS POR CATEGORÍA", "Base"])
        for c, v in datos["categorias"]:
            w.writerow([c, _num_es(v)])
        w.writerow([])
        w.writerow(["DETALLE DE INGRESOS"])
        w.writerow(["Fecha", "Número", "Cliente", "Base", "IVA", "Retención", "Total", "Estado"])
        cur = conn.cursor()
        cur.execute(
            """
            SELECT f.fecha, f.numero, c.nombre, f.base_total, f.iva_total, f.retencion_total,
                   f.total, f.estado
            FROM facturas f JOIN clientes c ON c.id = f.cliente_id
            WHERE f.estado IN ('emitida','cobrada') AND substr(f.fecha,1,4) = ?
            ORDER BY f.fecha, f.numero
            """,
            (str(año),),
        )
        for f in cur.fetchall():
            w.writerow([_fecha_es(f[0]), f[1], f[2], _num_es(Decimal(f[3] or "0")),
                        _num_es(Decimal(f[4] or "0")), _num_es(Decimal(f[5] or "0")),
                        _num_es(Decimal(f[6] or "0")), f[7]])
        for i in sorted(get_gastos(conn, año=año, tabla="ingresos"), key=lambda x: (x.fecha, x.id)):
            w.writerow([_fecha_es(i.fecha), i.numero_factura, i.proveedor, _num_es(i.base), _num_es(i.iva),
                        _num_es(i.retencion), _num_es(i.total), "añadido a mano"])
        w.writerow([])
        w.writerow(["DETALLE DE GASTOS"])
        w.writerow(["Fecha", "Proveedor", "NIF", "Nº factura", "Concepto", "Categoría",
                    "Base", "% IVA", "IVA", "Retención", "Total", "Archivo"])
        for g in sorted(get_gastos(conn, año=año), key=lambda x: (x.fecha, x.id)):
            w.writerow([_fecha_es(g.fecha), g.proveedor, g.nif_proveedor, g.numero_factura,
                        g.concepto, g.categoria, _num_es(g.base), _num_es(g.tipo_iva),
                        _num_es(g.iva), _num_es(g.retencion), _num_es(g.total), g.archivo])
    return destino


def _fecha_es(iso: str) -> str:
    try:
        return datetime.strptime(iso, "%Y-%m-%d").strftime("%d/%m/%Y")
    except Exception:
        return iso or ""


def buscar_proveedor_por_nif(conn: sqlite3.Connection, nif: str, tabla: str = "gastos") -> Optional[Dict[str, str]]:
    """Si ya hay gastos con ese NIF, devuelve el nombre y la categoría usados la última vez."""
    if not nif:
        return None
    cur = conn.cursor()
    cur.execute(
        f"SELECT proveedor, categoria FROM {_t(tabla)} WHERE UPPER(REPLACE(REPLACE(nif_proveedor,'-',''),' ','')) = ? "
        "ORDER BY fecha DESC, id DESC LIMIT 1",
        (nif.upper(),),
    )
    f = cur.fetchone()
    return {"proveedor": f[0], "categoria": f[1] or ""} if f else None


def buscar_gasto_duplicado(conn: sqlite3.Connection, g: "Gasto", tabla: str = "gastos") -> Optional["Gasto"]:
    """Otro gasto con el mismo nº de factura del mismo proveedor (o NIF)."""
    if not g.numero_factura.strip():
        return None
    cur = conn.cursor()
    cur.execute(
        f"""
        SELECT * FROM {_t(tabla)}
        WHERE LOWER(numero_factura) = LOWER(?) AND id != ?
          AND (LOWER(proveedor) = LOWER(?) OR (nif_proveedor != '' AND UPPER(nif_proveedor) = UPPER(?)))
        LIMIT 1
        """,
        (g.numero_factura.strip(), g.id or -1, g.proveedor.strip(), g.nif_proveedor.strip()),
    )
    f = cur.fetchone()
    return _fila_a_gasto(f) if f else None


# ----------------------------------------------------------
# Ingresos: facturas emitidas con el programa + ingresos añadidos
# ----------------------------------------------------------

@dataclass
class IngresoFila:
    origen: str            # "factura" (hecha con el programa) o "añadido"
    id: int
    fecha: str
    numero: str
    cliente: str
    base: Decimal
    iva: Decimal
    retencion: Decimal
    total: Decimal
    estado: str
    archivo: str
    desglose: Dict[Decimal, List[Decimal]]  # tipo IVA -> [base, cuota]


def get_ingresos(conn: sqlite3.Connection, año: Optional[int] = None,
                 trimestre: Optional[int] = None, texto: str = "") -> List[IngresoFila]:
    from app.calculos import calcular_importe_linea

    filas: List[IngresoFila] = []
    q = """
        SELECT f.id, f.numero, f.fecha, f.estado, f.base_total, f.iva_total, f.retencion_total,
               f.total, f.ruta_pdf, c.nombre
        FROM facturas f JOIN clientes c ON c.id = f.cliente_id
        WHERE f.estado IN ('emitida', 'cobrada')
    """
    params: List[Any] = []
    if año:
        q += " AND substr(f.fecha,1,4) = ?"
        params.append(str(año))
        if trimestre:
            m1 = (trimestre - 1) * 3 + 1
            q += " AND CAST(substr(f.fecha,6,2) AS INTEGER) BETWEEN ? AND ?"
            params += [m1, m1 + 2]
    if texto and texto.strip():
        t = f"%{texto.strip()}%"
        q += " AND (c.nombre LIKE ? OR f.numero LIKE ?)"
        params += [t, t]
    cur = conn.cursor()
    cur.execute(q, params)
    facturas = cur.fetchall()
    for f in facturas:
        desglose: Dict[Decimal, List[Decimal]] = {}
        cur.execute("SELECT cantidad, precio, descuento, tipo_iva FROM lineas_factura WHERE factura_id = ?", (f[0],))
        for l in cur.fetchall():
            tipo = Decimal(l[3])
            imp = calcular_importe_linea(Decimal(l[0]), Decimal(l[1]), Decimal(l[2]))
            desglose.setdefault(tipo, [Decimal("0"), Decimal("0")])[0] += imp
        for tipo, v in desglose.items():
            v[0] = redondear(v[0])
            v[1] = redondear(v[0] * tipo / Decimal("100"))
        filas.append(IngresoFila(
            "factura", f[0], f[2], f[1] or "", f[9], Decimal(f[4] or "0"), Decimal(f[5] or "0"),
            Decimal(f[6] or "0"), Decimal(f[7] or "0"), f[3], f[8] or "", desglose))

    for g in get_gastos(conn, año=año, trimestre=trimestre, texto=texto, tabla="ingresos"):
        filas.append(IngresoFila(
            "añadido", g.id, g.fecha, g.numero_factura, g.proveedor, g.base, g.iva, g.retencion,
            g.total, "añadido", g.archivo, {g.tipo_iva: [g.base, g.iva]}))
    filas.sort(key=lambda x: (x.fecha, x.numero), reverse=True)
    return filas


def resumir_ingresos(filas: List[IngresoFila]) -> Dict[str, Any]:
    tot = {"base": Decimal("0"), "iva": Decimal("0"), "retencion": Decimal("0"), "total": Decimal("0")}
    desglose: Dict[Decimal, List[Decimal]] = {}
    for f in filas:
        tot["base"] += f.base
        tot["iva"] += f.iva
        tot["retencion"] += f.retencion
        tot["total"] += f.total
        for tipo, (b, c) in f.desglose.items():
            d = desglose.setdefault(tipo, [Decimal("0"), Decimal("0")])
            d[0] += b
            d[1] += c
    return {
        "num": len(filas),
        **{k: redondear(v) for k, v in tot.items()},
        "desglose": [(t, redondear(v[0]), redondear(v[1])) for t, v in sorted(desglose.items(), reverse=True)],
    }
