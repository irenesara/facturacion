"""Módulo de base de datos SQLite para la aplicación de facturación."""

import json
import sqlite3
from datetime import datetime
from decimal import Decimal
from pathlib import Path
from typing import List, Optional, Tuple, Dict, Any

from app.carpetas import (
    normalizar_para_orden,
    limpiar_nombre_carpeta,
    asignar_nombre_carpeta,
    crear_carpeta_cliente,
    renombrar_carpeta_cliente,
    borrar_carpeta_cliente_si_vacia,
)
from app.config import get_carpeta_base, set_carpeta_base
from app.models import Emisor, Cliente, Producto, Factura, LineaFactura
from app.calculos import (
    calcular_totales,
    calcular_importe_linea,
    redondear,
    parse_fecha,
    formato_fecha,
)


def get_db_path(carpeta_base: Optional[Path] = None) -> Path:
    """Devuelve la ruta completa al archivo datos.db."""
    base = carpeta_base or get_carpeta_base()
    base.mkdir(parents=True, exist_ok=True)
    return base / "datos.db"


def get_connection(
    db_path: Optional[Path] = None, carpeta_base: Optional[Path] = None
) -> sqlite3.Connection:
    """Obtiene una conexión a SQLite con soporte para claves foráneas y filas como diccionarios."""
    if db_path is None:
        db_path = get_db_path(carpeta_base)

    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    init_db(conn)
    return conn


def init_db(conn: sqlite3.Connection) -> None:
    """Crea las tablas necesarias si no existen."""
    with conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS emisor (
                id INTEGER PRIMARY KEY CHECK (id = 1),
                nombre TEXT NOT NULL,
                nif TEXT NOT NULL,
                direccion TEXT NOT NULL,
                codigo_postal TEXT,
                ciudad TEXT,
                provincia TEXT,
                telefono TEXT,
                email TEXT,
                iban TEXT,
                porcentaje_retencion TEXT DEFAULT '15',
                ruta_logo TEXT,
                carpeta_base TEXT,
                iva_por_defecto TEXT DEFAULT '21'
            );
            """
        )

        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS clientes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                nombre TEXT NOT NULL COLLATE NOCASE UNIQUE,
                tipo TEXT NOT NULL DEFAULT 'particular',
                nif TEXT,
                direccion TEXT,
                codigo_postal TEXT,
                ciudad TEXT,
                provincia TEXT,
                email TEXT,
                telefono TEXT,
                carpeta TEXT,
                creado_en TEXT
            );
            """
        )

        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS productos (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                descripcion TEXT NOT NULL,
                precio TEXT NOT NULL,
                tipo_iva TEXT NOT NULL DEFAULT '21',
                activo INTEGER NOT NULL DEFAULT 1,
                veces_usado INTEGER DEFAULT 1,
                ultimo_uso TEXT DEFAULT ''
            );
            """
        )

        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS facturas (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                numero TEXT UNIQUE,
                fecha TEXT NOT NULL,
                vencimiento TEXT,
                cliente_id INTEGER NOT NULL,
                estado TEXT NOT NULL DEFAULT 'borrador',
                aplica_retencion INTEGER NOT NULL DEFAULT 0,
                porcentaje_retencion TEXT NOT NULL DEFAULT '15',
                notas TEXT,
                snapshot_emisor TEXT,
                snapshot_cliente TEXT,
                base_total TEXT DEFAULT '0.00',
                iva_total TEXT DEFAULT '0.00',
                retencion_total TEXT DEFAULT '0.00',
                total TEXT DEFAULT '0.00',
                ruta_pdf TEXT,
                fecha_cobro TEXT,
                FOREIGN KEY (cliente_id) REFERENCES clientes(id)
            );
            """
        )

        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS lineas_factura (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                factura_id INTEGER NOT NULL,
                orden INTEGER NOT NULL DEFAULT 0,
                concepto TEXT NOT NULL,
                cantidad TEXT NOT NULL DEFAULT '1',
                precio TEXT NOT NULL DEFAULT '0.00',
                descuento TEXT NOT NULL DEFAULT '0',
                tipo_iva TEXT NOT NULL DEFAULT '21',
                FOREIGN KEY (factura_id) REFERENCES facturas(id) ON DELETE CASCADE
            );
            """
        )

        # Migraciones seguras para bases de datos existentes
        cursor = conn.cursor()
        cursor.execute("PRAGMA table_info(emisor)")
        cols_emisor = [col[1] for col in cursor.fetchall()]
        if "iva_por_defecto" not in cols_emisor:
            conn.execute("ALTER TABLE emisor ADD COLUMN iva_por_defecto TEXT DEFAULT '21';")

        cursor.execute("PRAGMA table_info(productos)")
        cols_prod = [col[1] for col in cursor.fetchall()]
        if "veces_usado" not in cols_prod:
            conn.execute("ALTER TABLE productos ADD COLUMN veces_usado INTEGER DEFAULT 1;")
        if "ultimo_uso" not in cols_prod:
            conn.execute("ALTER TABLE productos ADD COLUMN ultimo_uso TEXT DEFAULT '';")

    # Tabla de gastos (facturas recibidas)
    from app.gastos import init_tabla_gastos
    init_tabla_gastos(conn)


# ==========================================================
# EMISOR
# ==========================================================


def get_emisor(conn: sqlite3.Connection) -> Optional[Emisor]:
    """Obtiene los datos del emisor (id=1) o None si aún no se ha configurado."""
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM emisor WHERE id = 1")
    fila = cursor.fetchone()
    if not fila:
        return None

    iva_def = Decimal("21")
    if "iva_por_defecto" in fila.keys() and fila["iva_por_defecto"]:
        try:
            iva_def = Decimal(fila["iva_por_defecto"])
        except Exception:
            iva_def = Decimal("21")

    return Emisor(
        id=fila["id"],
        nombre=fila["nombre"] or "",
        nif=fila["nif"] or "",
        direccion=fila["direccion"] or "",
        codigo_postal=fila["codigo_postal"] or "",
        ciudad=fila["ciudad"] or "",
        provincia=fila["provincia"] or "",
        telefono=fila["telefono"] or "",
        email=fila["email"] or "",
        iban=fila["iban"] or "",
        porcentaje_retencion=Decimal(fila["porcentaje_retencion"] or "15"),
        ruta_logo=fila["ruta_logo"] or "",
        carpeta_base=fila["carpeta_base"] or "",
        iva_por_defecto=iva_def,
    )


def save_emisor(conn: sqlite3.Connection, emisor: Emisor) -> None:
    """Inserta o actualiza los datos del emisor."""
    if not emisor.nombre.strip():
        raise ValueError("El nombre del emisor es obligatorio.")
    if not emisor.nif.strip():
        raise ValueError("El NIF del emisor es obligatorio.")
    if not emisor.direccion.strip():
        raise ValueError("La dirección del emisor es obligatoria.")

    with conn:
        conn.execute(
            """
            INSERT INTO emisor (
                id, nombre, nif, direccion, codigo_postal, ciudad, provincia,
                telefono, email, iban, porcentaje_retencion, ruta_logo, carpeta_base, iva_por_defecto
            ) VALUES (1, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(id) DO UPDATE SET
                nombre = excluded.nombre,
                nif = excluded.nif,
                direccion = excluded.direccion,
                codigo_postal = excluded.codigo_postal,
                ciudad = excluded.ciudad,
                provincia = excluded.provincia,
                telefono = excluded.telefono,
                email = excluded.email,
                iban = excluded.iban,
                porcentaje_retencion = excluded.porcentaje_retencion,
                ruta_logo = excluded.ruta_logo,
                carpeta_base = excluded.carpeta_base,
                iva_por_defecto = excluded.iva_por_defecto;
            """,
            (
                emisor.nombre.strip(),
                emisor.nif.strip(),
                emisor.direccion.strip(),
                emisor.codigo_postal.strip(),
                emisor.ciudad.strip(),
                emisor.provincia.strip(),
                emisor.telefono.strip(),
                emisor.email.strip(),
                emisor.iban.strip(),
                str(emisor.porcentaje_retencion),
                emisor.ruta_logo.strip(),
                emisor.carpeta_base.strip(),
                str(emisor.iva_por_defecto),
            ),
        )


def is_emisor_completo(conn: sqlite3.Connection) -> bool:
    """Comprueba si los campos obligatorios del emisor están rellenos."""
    emisor = get_emisor(conn)
    if not emisor:
        return False
    return bool(emisor.nombre.strip() and emisor.nif.strip() and emisor.direccion.strip())


# ==========================================================
# CLIENTES
# ==========================================================


def get_clientes(conn: sqlite3.Connection, filtro: str = "") -> List[Cliente]:
    """Obtiene todos los clientes ordenados alfabéticamente (sin distinguir mayúsculas ni tildes).

    Incluye el recuento de facturas.
    """
    cursor = conn.cursor()
    query = """
        SELECT c.*, COUNT(f.id) as num_facturas
        FROM clientes c
        LEFT JOIN facturas f ON f.cliente_id = c.id
    """
    params: List[Any] = []
    if filtro and filtro.strip():
        f = f"%{filtro.strip()}%"
        query += " WHERE c.nombre LIKE ? OR c.nif LIKE ?"
        params.extend([f, f])

    query += " GROUP BY c.id"

    cursor.execute(query, params)
    filas = cursor.fetchall()

    clientes = []
    for fila in filas:
        clientes.append(
            Cliente(
                id=fila["id"],
                nombre=fila["nombre"],
                tipo=fila["tipo"],
                nif=fila["nif"] or "",
                direccion=fila["direccion"] or "",
                codigo_postal=fila["codigo_postal"] or "",
                ciudad=fila["ciudad"] or "",
                provincia=fila["provincia"] or "",
                email=fila["email"] or "",
                telefono=fila["telefono"] or "",
                carpeta=fila["carpeta"] or "",
                creado_en=fila["creado_en"] or "",
                numero_facturas=fila["num_facturas"],
            )
        )

    # Ordenar alfabéticamente sin distinguir tildes ni mayúsculas (Criterio 2)
    clientes.sort(key=lambda c: normalizar_para_orden(c.nombre))
    return clientes


def get_cliente(conn: sqlite3.Connection, cliente_id: int) -> Optional[Cliente]:
    """Obtiene un cliente por su id."""
    cursor = conn.cursor()
    cursor.execute(
        """
        SELECT c.*, COUNT(f.id) as num_facturas
        FROM clientes c
        LEFT JOIN facturas f ON f.cliente_id = c.id
        WHERE c.id = ?
        GROUP BY c.id
        """,
        (cliente_id,),
    )
    fila = cursor.fetchone()
    if not fila:
        return None

    return Cliente(
        id=fila["id"],
        nombre=fila["nombre"],
        tipo=fila["tipo"],
        nif=fila["nif"] or "",
        direccion=fila["direccion"] or "",
        codigo_postal=fila["codigo_postal"] or "",
        ciudad=fila["ciudad"] or "",
        provincia=fila["provincia"] or "",
        email=fila["email"] or "",
        telefono=fila["telefono"] or "",
        carpeta=fila["carpeta"] or "",
        creado_en=fila["creado_en"] or "",
        numero_facturas=fila["num_facturas"],
    )


def save_cliente(
    conn: sqlite3.Connection, cliente: Cliente, carpeta_base: Path
) -> int:
    """Crea o actualiza un cliente.

    - Valida nombre obligatorio y único (sin distinguir mayúsculas).
    - Si tipo = empresa, NIF es obligatorio.
    - Crea o renombra la carpeta del cliente en disco.
    - Actualiza las rutas de PDF si se renombra la carpeta.
    """
    nombre = cliente.nombre.strip()
    if not nombre:
        raise ValueError("El nombre del cliente es obligatorio.")

    tipo = cliente.tipo.strip().lower()
    if tipo not in ("particular", "empresa"):
        tipo = "particular"

    nif = cliente.nif.strip()
    if tipo == "empresa" and not nif:
        raise ValueError("El NIF es obligatorio para clientes de tipo empresa.")

    cursor = conn.cursor()

    # Comprobar unicidad de nombre (insensible a mayúsculas)
    if cliente.id:
        cursor.execute(
            "SELECT id FROM clientes WHERE LOWER(nombre) = LOWER(?) AND id != ?",
            (nombre, cliente.id),
        )
    else:
        cursor.execute(
            "SELECT id FROM clientes WHERE LOWER(nombre) = LOWER(?)",
            (nombre,),
        )
    if cursor.fetchone():
        raise ValueError(f"Ya existe un cliente con el nombre '{nombre}'.")

    # Determinar nombre de carpeta
    nombre_limpio = limpiar_nombre_carpeta(nombre, fallback_id=cliente.id)

    if cliente.id:
        # Edición de cliente existente
        cliente_actual = get_cliente(conn, cliente.id)
        carpeta_anterior = cliente_actual.carpeta if cliente_actual else ""
        nueva_carpeta = asignar_nombre_carpeta(
            carpeta_base, nombre_limpio, carpeta_actual=carpeta_anterior
        )
        cliente.carpeta = nueva_carpeta

        if carpeta_anterior and carpeta_anterior != nueva_carpeta:
            renombrar_carpeta_cliente(carpeta_base, carpeta_anterior, nueva_carpeta)
            # Actualizar rutas de PDF guardadas en la base de datos
            actualizar_rutas_pdf_cliente(
                conn, cliente.id, carpeta_anterior, nueva_carpeta, carpeta_base
            )
        else:
            crear_carpeta_cliente(carpeta_base, nueva_carpeta)

        with conn:
            conn.execute(
                """
                UPDATE clientes SET
                    nombre = ?, tipo = ?, nif = ?, direccion = ?, codigo_postal = ?,
                    ciudad = ?, provincia = ?, email = ?, telefono = ?, carpeta = ?
                WHERE id = ?
                """,
                (
                    nombre,
                    tipo,
                    nif,
                    cliente.direccion.strip(),
                    cliente.codigo_postal.strip(),
                    cliente.ciudad.strip(),
                    cliente.provincia.strip(),
                    cliente.email.strip(),
                    cliente.telefono.strip(),
                    nueva_carpeta,
                    cliente.id,
                ),
            )
        return cliente.id

    else:
        # Nuevo cliente
        nueva_carpeta = asignar_nombre_carpeta(carpeta_base, nombre_limpio)
        crear_carpeta_cliente(carpeta_base, nueva_carpeta)
        cliente.carpeta = nueva_carpeta
        creado_en = datetime.now().isoformat()
        cliente.creado_en = creado_en

        with conn:
            cursor.execute(
                """
                INSERT INTO clientes (
                    nombre, tipo, nif, direccion, codigo_postal, ciudad, provincia,
                    email, telefono, carpeta, creado_en
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    nombre,
                    tipo,
                    nif,
                    cliente.direccion.strip(),
                    cliente.codigo_postal.strip(),
                    cliente.ciudad.strip(),
                    cliente.provincia.strip(),
                    cliente.email.strip(),
                    cliente.telefono.strip(),
                    nueva_carpeta,
                    creado_en,
                ),
            )
            nuevo_id = cursor.lastrowid
            cliente.id = nuevo_id
            return nuevo_id


def delete_cliente(
    conn: sqlite3.Connection, cliente_id: int, carpeta_base: Path
) -> None:
    """Borra un cliente si no tiene facturas (emitidas o borradores).

    Borra su carpeta en disco únicamente si está vacía.
    """
    cliente = get_cliente(conn, cliente_id)
    if not cliente:
        return

    if cliente.numero_facturas > 0:
        raise ValueError(
            f"No se puede borrar el cliente '{cliente.nombre}' porque tiene {cliente.numero_facturas} factura(s) asociadas."
        )

    with conn:
        conn.execute("DELETE FROM clientes WHERE id = ?", (cliente_id,))

    if cliente.carpeta:
        borrar_carpeta_cliente_si_vacia(carpeta_base, cliente.carpeta)


def actualizar_rutas_pdf_cliente(
    conn: sqlite3.Connection,
    cliente_id: int,
    carpeta_anterior: str,
    carpeta_nueva: str,
    carpeta_base: Path,
) -> None:
    """Actualiza los campos ruta_pdf en facturas cuando se renombra la carpeta de un cliente."""
    cursor = conn.cursor()
    cursor.execute(
        "SELECT id, ruta_pdf FROM facturas WHERE cliente_id = ? AND ruta_pdf IS NOT NULL",
        (cliente_id,),
    )
    filas = cursor.fetchall()
    with conn:
        for f in filas:
            f_id = f["id"]
            ruta_actual = f["ruta_pdf"]
            if ruta_actual:
                p = Path(ruta_actual)
                # Reemplazar carpeta_anterior por carpeta_nueva
                nueva_ruta = carpeta_base / "Clientes" / carpeta_nueva / p.name
                conn.execute(
                    "UPDATE facturas SET ruta_pdf = ? WHERE id = ?",
                    (str(nueva_ruta), f_id),
                )


# ==========================================================
# PRODUCTOS
# ==========================================================


def get_productos(
    conn: sqlite3.Connection, solo_activos: bool = False
) -> List[Producto]:
    """Obtiene los conceptos del catálogo / historial."""
    cursor = conn.cursor()
    if solo_activos:
        cursor.execute("SELECT * FROM productos WHERE activo = 1 ORDER BY descripcion ASC")
    else:
        cursor.execute("SELECT * FROM productos ORDER BY descripcion ASC")

    filas = cursor.fetchall()
    return [
        Producto(
            id=f["id"],
            descripcion=f["descripcion"],
            precio=Decimal(f["precio"]),
            tipo_iva=Decimal(f["tipo_iva"]),
            activo=f["activo"],
            veces_usado=f["veces_usado"] if "veces_usado" in f.keys() and f["veces_usado"] is not None else 1,
            ultimo_uso=f["ultimo_uso"] if "ultimo_uso" in f.keys() and f["ultimo_uso"] is not None else "",
        )
        for f in filas
    ]


def get_producto(conn: sqlite3.Connection, producto_id: int) -> Optional[Producto]:
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM productos WHERE id = ?", (producto_id,))
    fila = cursor.fetchone()
    if not fila:
        return None
    return Producto(
        id=fila["id"],
        descripcion=fila["descripcion"],
        precio=Decimal(fila["precio"]),
        tipo_iva=Decimal(fila["tipo_iva"]),
        activo=fila["activo"],
        veces_usado=fila["veces_usado"] if "veces_usado" in fila.keys() and fila["veces_usado"] is not None else 1,
        ultimo_uso=fila["ultimo_uso"] if "ultimo_uso" in fila.keys() and fila["ultimo_uso"] is not None else "",
    )


def save_producto(conn: sqlite3.Connection, producto: Producto) -> int:
    """Guarda o actualiza un producto / concepto."""
    desc = producto.descripcion.strip()
    if not desc:
        raise ValueError("La descripción del producto es obligatoria.")

    precio = redondear(producto.precio)
    if precio < Decimal("0.00"):
        raise ValueError("El precio del producto no puede ser negativo.")

    tipo_iva = redondear(producto.tipo_iva)

    with conn:
        cursor = conn.cursor()
        if producto.id:
            cursor.execute(
                """
                UPDATE productos SET
                    descripcion = ?, precio = ?, tipo_iva = ?, activo = ?,
                    veces_usado = ?, ultimo_uso = ?
                WHERE id = ?
                """,
                (
                    desc,
                    str(precio),
                    str(tipo_iva),
                    producto.activo,
                    producto.veces_usado,
                    producto.ultimo_uso or "",
                    producto.id,
                ),
            )
            return producto.id
        else:
            cursor.execute(
                """
                INSERT INTO productos (descripcion, precio, tipo_iva, activo, veces_usado, ultimo_uso)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    desc,
                    str(precio),
                    str(tipo_iva),
                    producto.activo,
                    producto.veces_usado,
                    producto.ultimo_uso or "",
                ),
            )
            return cursor.lastrowid


def registrar_o_actualizar_concepto(
    conn: sqlite3.Connection,
    descripcion: str,
    precio: Decimal,
    tipo_iva: Decimal,
    fecha: str,
) -> None:
    """Al emitir una factura:

    - Si el concepto no existe (comparando sin mayúsculas ni tildes), se inserta.
    - Si existe, se actualizan precio, tipo_iva, veces_usado += 1, y ultimo_uso.
    """
    desc = descripcion.strip()
    if not desc:
        return

    desc_norm = normalizar_para_orden(desc)
    cursor = conn.cursor()
    cursor.execute("SELECT id, descripcion, veces_usado FROM productos")
    filas = cursor.fetchall()

    coincidente = None
    for f in filas:
        if normalizar_para_orden(f["descripcion"]) == desc_norm:
            coincidente = f
            break

    with conn:
        if coincidente:
            veces = (coincidente["veces_usado"] or 1) + 1
            cursor.execute(
                """
                UPDATE productos SET
                    precio = ?,
                    tipo_iva = ?,
                    veces_usado = ?,
                    ultimo_uso = ?
                WHERE id = ?
                """,
                (str(redondear(precio)), str(redondear(tipo_iva)), veces, fecha, coincidente["id"]),
            )
        else:
            cursor.execute(
                """
                INSERT INTO productos (descripcion, precio, tipo_iva, activo, veces_usado, ultimo_uso)
                VALUES (?, ?, ?, 1, 1, ?)
                """,
                (desc, str(redondear(precio)), str(redondear(tipo_iva)), fecha),
            )


def es_subsecuencia(sub: str, texto: str) -> bool:
    """Comprueba si los caracteres de 'sub' aparecen en orden dentro de 'texto'."""
    if not sub:
        return True
    it = iter(texto)
    return all(c in it for c in sub)


def buscar_clientes_autocompletar(
    conn: sqlite3.Connection, texto: str
) -> List[Tuple[str, Cliente]]:
    """Busca clientes por nombre y NIF sin distinguir mayúsculas ni tildes.

    Primero los que empiezan por el texto, luego los que lo contienen,
    luego los que coinciden por subsecuencia.
    Dentro de cada grupo, los más usados (num_facturas) primero. Máximo 8.
    La etiqueta muestra: 'Nombre — NIF — Ciudad'.
    """
    if not texto or not texto.strip():
        return []

    t_norm = normalizar_para_orden(texto.strip())
    clientes = get_clientes(conn)

    empiezan = []
    contienen = []
    otros = []

    for c in clientes:
        nom_norm = normalizar_para_orden(c.nombre)
        nif_norm = normalizar_para_orden(c.nif)
        if nom_norm.startswith(t_norm) or (nif_norm and nif_norm.startswith(t_norm)):
            empiezan.append(c)
        elif t_norm in nom_norm or (nif_norm and t_norm in nif_norm):
            contienen.append(c)
        elif es_subsecuencia(t_norm, nom_norm) or (nif_norm and es_subsecuencia(t_norm, nif_norm)):
            otros.append(c)

    # Ordenar por más usados (facturas desc) y luego alfabético
    empiezan.sort(key=lambda x: (-x.numero_facturas, normalizar_para_orden(x.nombre)))
    contienen.sort(key=lambda x: (-x.numero_facturas, normalizar_para_orden(x.nombre)))
    otros.sort(key=lambda x: (-x.numero_facturas, normalizar_para_orden(x.nombre)))

    resultados = (empiezan + contienen + otros)[:8]
    salida = []
    for c in resultados:
        nif_str = c.nif if c.nif else "Sin NIF"
        ciudad_str = c.ciudad if c.ciudad else "Sin Ciudad"
        etiqueta = f"{c.nombre} — {nif_str} — {ciudad_str}"
        salida.append((etiqueta, c))
    return salida


def buscar_cliente_por_nombre_exacto(
    conn: sqlite3.Connection, nombre: str
) -> Optional[Cliente]:
    """Busca un cliente cuyo nombre coincida exactamente (sin distinguir mayúsculas/tildes)."""
    if not nombre or not nombre.strip():
        return None
    target = normalizar_para_orden(nombre.strip())
    clientes = get_clientes(conn)
    for c in clientes:
        if normalizar_para_orden(c.nombre) == target:
            return c
    return None


def buscar_conceptos_autocompletar(
    conn: sqlite3.Connection, texto: str
) -> List[Tuple[str, Producto]]:
    """Busca conceptos activos en el historial sin distinguir mayúsculas ni tildes.

    Primero los que empiezan por el texto, luego los que lo contienen.
    Dentro de cada grupo, los más usados/recientes primero. Máximo 8.
    """
    if not texto or not texto.strip():
        return []

    t_norm = normalizar_para_orden(texto.strip())
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM productos WHERE activo = 1")
    filas = cursor.fetchall()

    conceptos = [
        Producto(
            id=f["id"],
            descripcion=f["descripcion"],
            precio=Decimal(f["precio"]),
            tipo_iva=Decimal(f["tipo_iva"]),
            activo=f["activo"],
            veces_usado=f["veces_usado"] if "veces_usado" in f.keys() and f["veces_usado"] is not None else 1,
            ultimo_uso=f["ultimo_uso"] if "ultimo_uso" in f.keys() and f["ultimo_uso"] is not None else "",
        )
        for f in filas
    ]

    empiezan = []
    contienen = []
    otros = []

    for p in conceptos:
        desc_norm = normalizar_para_orden(p.descripcion)
        if desc_norm.startswith(t_norm):
            empiezan.append(p)
        elif t_norm in desc_norm:
            contienen.append(p)
        elif es_subsecuencia(t_norm, desc_norm):
            otros.append(p)

    # Ordenar por veces_usado desc, luego ultimo_uso desc, luego alfabético
    empiezan.sort(key=lambda x: (-x.veces_usado, x.ultimo_uso or "", normalizar_para_orden(x.descripcion)))
    contienen.sort(key=lambda x: (-x.veces_usado, x.ultimo_uso or "", normalizar_para_orden(x.descripcion)))
    otros.sort(key=lambda x: (-x.veces_usado, x.ultimo_uso or "", normalizar_para_orden(x.descripcion)))

    resultados = (empiezan + contienen + otros)[:8]
    return [(p.descripcion, p) for p in resultados]


def toggle_producto_activo(conn: sqlite3.Connection, producto_id: int) -> int:
    """Alterna el estado activo de un producto (1 <-> 0)."""
    with conn:
        cursor = conn.cursor()
        cursor.execute(
            "UPDATE productos SET activo = CASE WHEN activo = 1 THEN 0 ELSE 1 END WHERE id = ?",
            (producto_id,),
        )
        cursor.execute("SELECT activo FROM productos WHERE id = ?", (producto_id,))
        fila = cursor.fetchone()
        return fila["activo"] if fila else 0


# ==========================================================
# FACTURAS Y LÍNEAS
# ==========================================================


def get_facturas(
    conn: sqlite3.Connection,
    cliente_id: Optional[int] = None,
    desde_fecha: Optional[str] = None,
    hasta_fecha: Optional[str] = None,
    estado: Optional[str] = None,
) -> List[Factura]:
    """Obtiene facturas según los filtros proporcionados."""
    query = """
        SELECT f.*, c.nombre as cliente_nombre
        FROM facturas f
        JOIN clientes c ON f.cliente_id = c.id
        WHERE 1=1
    """
    params: List[Any] = []

    if cliente_id:
        query += " AND f.cliente_id = ?"
        params.append(cliente_id)

    if desde_fecha and desde_fecha.strip():
        query += " AND f.fecha >= ?"
        params.append(parse_fecha(desde_fecha))

    if hasta_fecha and hasta_fecha.strip():
        query += " AND f.fecha <= ?"
        params.append(parse_fecha(hasta_fecha))

    if estado and estado.strip() and estado.lower() != "todos":
        query += " AND LOWER(f.estado) = ?"
        params.append(estado.strip().lower())

    query += " ORDER BY f.fecha DESC, f.numero DESC, f.id DESC"

    cursor = conn.cursor()
    cursor.execute(query, params)
    filas = cursor.fetchall()

    resultado = []
    for fila in filas:
        resultado.append(
            Factura(
                id=fila["id"],
                numero=fila["numero"],
                fecha=fila["fecha"],
                vencimiento=fila["vencimiento"],
                cliente_id=fila["cliente_id"],
                estado=fila["estado"],
                aplica_retencion=fila["aplica_retencion"],
                porcentaje_retencion=Decimal(fila["porcentaje_retencion"] or "15"),
                notas=fila["notas"] or "",
                snapshot_emisor=fila["snapshot_emisor"],
                snapshot_cliente=fila["snapshot_cliente"],
                base_total=Decimal(fila["base_total"] or "0.00"),
                iva_total=Decimal(fila["iva_total"] or "0.00"),
                retencion_total=Decimal(fila["retencion_total"] or "0.00"),
                total=Decimal(fila["total"] or "0.00"),
                ruta_pdf=fila["ruta_pdf"],
                fecha_cobro=fila["fecha_cobro"],
                cliente_nombre=fila["cliente_nombre"],
            )
        )
    return resultado


def get_factura(conn: sqlite3.Connection, factura_id: int) -> Optional[Factura]:
    """Obtiene una factura con sus líneas cargadas."""
    cursor = conn.cursor()
    cursor.execute(
        """
        SELECT f.*, c.nombre as cliente_nombre
        FROM facturas f
        JOIN clientes c ON f.cliente_id = c.id
        WHERE f.id = ?
        """,
        (factura_id,),
    )
    fila = cursor.fetchone()
    if not fila:
        return None

    # Cargar líneas
    cursor.execute(
        """
        SELECT * FROM lineas_factura 
        WHERE factura_id = ? 
        ORDER BY orden ASC, id ASC
        """,
        (factura_id,),
    )
    filas_lineas = cursor.fetchall()

    lineas: List[LineaFactura] = []
    for fl in filas_lineas:
        cant = Decimal(fl["cantidad"])
        prec = Decimal(fl["precio"])
        dto = Decimal(fl["descuento"])
        tipo = Decimal(fl["tipo_iva"])
        imp = calcular_importe_linea(cant, prec, dto)
        lineas.append(
            LineaFactura(
                id=fl["id"],
                factura_id=fl["factura_id"],
                orden=fl["orden"],
                concepto=fl["concepto"],
                cantidad=cant,
                precio=prec,
                descuento=dto,
                tipo_iva=tipo,
                importe=imp,
            )
        )

    return Factura(
        id=fila["id"],
        numero=fila["numero"],
        fecha=fila["fecha"],
        vencimiento=fila["vencimiento"],
        cliente_id=fila["cliente_id"],
        estado=fila["estado"],
        aplica_retencion=fila["aplica_retencion"],
        porcentaje_retencion=Decimal(fila["porcentaje_retencion"] or "15"),
        notas=fila["notas"] or "",
        snapshot_emisor=fila["snapshot_emisor"],
        snapshot_cliente=fila["snapshot_cliente"],
        base_total=Decimal(fila["base_total"] or "0.00"),
        iva_total=Decimal(fila["iva_total"] or "0.00"),
        retencion_total=Decimal(fila["retencion_total"] or "0.00"),
        total=Decimal(fila["total"] or "0.00"),
        ruta_pdf=fila["ruta_pdf"],
        fecha_cobro=fila["fecha_cobro"],
        cliente_nombre=fila["cliente_nombre"],
        lineas=lineas,
    )


def save_borrador_factura(conn: sqlite3.Connection, factura: Factura) -> int:
    """Guarda o actualiza una factura en estado borrador junto con sus líneas.

    Si la factura ya está emitida o cobrada, no se puede modificar (inmutabilidad).
    """
    if factura.id:
        actual = get_factura(conn, factura.id)
        if actual and actual.estado != "borrador":
            raise ValueError(
                f"La factura {actual.numero or actual.id} está {actual.estado} y no se puede modificar."
            )

    if not factura.cliente_id:
        raise ValueError("Debe seleccionar un cliente para la factura.")

    if not factura.lineas:
        raise ValueError("La factura debe tener al menos una línea.")

    # Validar líneas
    for i, linea in enumerate(factura.lineas, start=1):
        if not linea.concepto.strip():
            raise ValueError(f"La línea {i} debe tener un concepto.")
        if linea.cantidad <= Decimal("0"):
            raise ValueError(f"La línea {i} debe tener una cantidad mayor que 0.")
        if linea.precio < Decimal("0"):
            raise ValueError(f"La línea {i} no puede tener un precio negativo.")
        if not (Decimal("0") <= linea.descuento <= Decimal("100")):
            raise ValueError(f"El descuento de la línea {i} debe estar entre 0% y 100%.")

    # Calcular totales actuales del borrador
    totales = calcular_totales(
        factura.lineas,
        aplica_retencion=bool(factura.aplica_retencion),
        porcentaje_retencion=factura.porcentaje_retencion,
    )

    fecha_iso = parse_fecha(factura.fecha) if factura.fecha else datetime.now().strftime("%Y-%m-%d")
    venc_iso = parse_fecha(factura.vencimiento) if factura.vencimiento else None

    with conn:
        cursor = conn.cursor()
        if factura.id:
            factura_id = factura.id
            cursor.execute(
                """
                UPDATE facturas SET
                    fecha = ?, vencimiento = ?, cliente_id = ?,
                    aplica_retencion = ?, porcentaje_retencion = ?,
                    notas = ?, base_total = ?, iva_total = ?,
                    retencion_total = ?, total = ?
                WHERE id = ? AND estado = 'borrador'
                """,
                (
                    fecha_iso,
                    venc_iso,
                    factura.cliente_id,
                    factura.aplica_retencion,
                    str(factura.porcentaje_retencion),
                    factura.notas.strip(),
                    str(totales.base_total),
                    str(totales.iva_total),
                    str(totales.retencion_total),
                    str(totales.total),
                    factura_id,
                ),
            )
            # Eliminar líneas anteriores para reemplazarlas
            cursor.execute("DELETE FROM lineas_factura WHERE factura_id = ?", (factura_id,))
        else:
            cursor.execute(
                """
                INSERT INTO facturas (
                    numero, fecha, vencimiento, cliente_id, estado,
                    aplica_retencion, porcentaje_retencion, notas,
                    base_total, iva_total, retencion_total, total
                ) VALUES (NULL, ?, ?, ?, 'borrador', ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    fecha_iso,
                    venc_iso,
                    factura.cliente_id,
                    factura.aplica_retencion,
                    str(factura.porcentaje_retencion),
                    factura.notas.strip(),
                    str(totales.base_total),
                    str(totales.iva_total),
                    str(totales.retencion_total),
                    str(totales.total),
                ),
            )
            factura_id = cursor.lastrowid

        # Insertar líneas
        for orden, linea in enumerate(factura.lineas):
            cursor.execute(
                """
                INSERT INTO lineas_factura (
                    factura_id, orden, concepto, cantidad, precio, descuento, tipo_iva
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    factura_id,
                    orden,
                    linea.concepto.strip(),
                    str(linea.cantidad),
                    str(linea.precio),
                    str(linea.descuento),
                    str(linea.tipo_iva),
                ),
            )

    return factura_id


def delete_factura_borrador(conn: sqlite3.Connection, factura_id: int) -> None:
    """Borra una factura únicamente si su estado es 'borrador'."""
    factura = get_factura(conn, factura_id)
    if not factura:
        return
    if factura.estado != "borrador":
        raise ValueError(
            f"No se puede borrar la factura {factura.numero or factura.id} porque está {factura.estado}."
        )

    with conn:
        conn.execute("DELETE FROM facturas WHERE id = ?", (factura_id,))


def emitir_factura_en_bd(
    conn: sqlite3.Connection,
    factura_id: int,
    numero: str,
    snapshot_emisor: str,
    snapshot_cliente: str,
    base_total: Decimal,
    iva_total: Decimal,
    retencion_total: Decimal,
    total: Decimal,
    ruta_pdf: str,
) -> None:
    """Pasa una factura a estado 'emitida', guardando el número asignado, los snapshots y la ruta del PDF."""
    with conn:
        conn.execute(
            """
            UPDATE facturas SET
                numero = ?,
                estado = 'emitida',
                snapshot_emisor = ?,
                snapshot_cliente = ?,
                base_total = ?,
                iva_total = ?,
                retencion_total = ?,
                total = ?,
                ruta_pdf = ?
            WHERE id = ? AND estado = 'borrador'
            """,
            (
                numero,
                snapshot_emisor,
                snapshot_cliente,
                str(base_total),
                str(iva_total),
                str(retencion_total),
                str(total),
                ruta_pdf,
                factura_id,
            ),
        )


def marcar_factura_cobrada(
    conn: sqlite3.Connection, factura_id: int, fecha_cobro: str
) -> None:
    """Marca una factura emitida como cobrada con la fecha indicada."""
    factura = get_factura(conn, factura_id)
    if not factura:
        raise ValueError("Factura no encontrada.")
    if factura.estado != "emitida":
        raise ValueError("Solo se pueden cobrar facturas en estado 'emitida'.")

    fecha_cobro_iso = parse_fecha(fecha_cobro)
    with conn:
        conn.execute(
            "UPDATE facturas SET estado = 'cobrada', fecha_cobro = ? WHERE id = ?",
            (fecha_cobro_iso, factura_id),
        )


def desmarcar_factura_cobrada(conn: sqlite3.Connection, factura_id: int) -> None:
    """Devuelve una factura cobrada a estado 'emitida' (deshacer cobro)."""
    factura = get_factura(conn, factura_id)
    if not factura:
        raise ValueError("Factura no encontrada.")
    if factura.estado != "cobrada":
        raise ValueError("Solo se pueden desmarcar facturas en estado 'cobrada'.")

    with conn:
        conn.execute(
            "UPDATE facturas SET estado = 'emitida', fecha_cobro = NULL WHERE id = ?",
            (factura_id,),
        )


# ==========================================================
# RESUMEN TRIMESTRAL
# ==========================================================


def get_resumen_trimestre(
    conn: sqlite3.Connection, año: int, trimestre: int
) -> Dict[str, Any]:
    """Calcula el resumen de facturación de un trimestre específico:

    - Trimestres:
        T1: 01-01 a 03-31
        T2: 04-01 a 06-30
        T3: 07-01 a 09-30
        T4: 10-01 a 12-31
    - Solo tiene en cuenta facturas emitidas y cobradas.
    - Devuelve base total, IVA total, retención total, total facturado y desglose de IVA por tipo.
    """
    fechas_trimestres = {
        1: (f"{año}-01-01", f"{año}-03-31"),
        2: (f"{año}-04-01", f"{año}-06-30"),
        3: (f"{año}-07-01", f"{año}-09-30"),
        4: (f"{año}-10-01", f"{año}-12-31"),
    }
    if trimestre not in fechas_trimestres:
        raise ValueError(f"Trimestre inválido: {trimestre}. Debe ser 1, 2, 3 o 4.")

    inicio, fin = fechas_trimestres[trimestre]

    cursor = conn.cursor()
    # Buscar facturas emitidas o cobradas en el rango de fechas
    cursor.execute(
        """
        SELECT id, base_total, iva_total, retencion_total, total
        FROM facturas
        WHERE estado IN ('emitida', 'cobrada')
          AND fecha >= ? AND fecha <= ?
        """,
        (inicio, fin),
    )
    facturas_periodo = cursor.fetchall()

    base_total = Decimal("0.00")
    iva_total = Decimal("0.00")
    retencion_total = Decimal("0.00")
    total = Decimal("0.00")
    facturas_ids = [f["id"] for f in facturas_periodo]

    for f in facturas_periodo:
        base_total += Decimal(f["base_total"] or "0.00")
        iva_total += Decimal(f["iva_total"] or "0.00")
        retencion_total += Decimal(f["retencion_total"] or "0.00")
        total += Decimal(f["total"] or "0.00")

    # Para el desglose exacto por tipo de IVA del trimestre:
    bases_por_tipo: Dict[Decimal, Decimal] = {}
    if facturas_ids:
        placeholders = ",".join("?" * len(facturas_ids))
        cursor.execute(
            f"""
            SELECT cantidad, precio, descuento, tipo_iva
            FROM lineas_factura
            WHERE factura_id IN ({placeholders})
            """,
            facturas_ids,
        )
        lineas = cursor.fetchall()
        for l in lineas:
            cant = Decimal(l["cantidad"])
            prec = Decimal(l["precio"])
            dto = Decimal(l["descuento"])
            tipo = Decimal(l["tipo_iva"])
            imp = calcular_importe_linea(cant, prec, dto)
            bases_por_tipo[tipo] = bases_por_tipo.get(tipo, Decimal("0.00")) + imp

    desglose_iva = []
    for tipo in sorted(bases_por_tipo.keys(), reverse=True):
        b = redondear(bases_por_tipo[tipo])
        c = redondear(b * (tipo / Decimal("100")))
        desglose_iva.append({"tipo_iva": tipo, "base": b, "cuota": c})

    return {
        "año": año,
        "trimestre": trimestre,
        "num_facturas": len(facturas_periodo),
        "base_total": redondear(base_total),
        "iva_total": redondear(iva_total),
        "retencion_total": redondear(retencion_total),
        "total": redondear(total),
        "desglose_iva": desglose_iva,
    }
