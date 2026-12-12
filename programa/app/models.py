from dataclasses import dataclass, field
from decimal import Decimal
from typing import Optional, List


@dataclass
class Emisor:
    id: int = 1
    nombre: str = ""
    nif: str = ""
    direccion: str = ""
    codigo_postal: str = ""
    ciudad: str = ""
    provincia: str = ""
    telefono: str = ""
    email: str = ""
    iban: str = ""
    porcentaje_retencion: Decimal = Decimal("15")
    ruta_logo: str = ""
    carpeta_base: str = ""
    iva_por_defecto: Decimal = Decimal("21")


@dataclass
class Cliente:
    id: Optional[int] = None
    nombre: str = ""
    tipo: str = "particular"  # "particular" o "empresa"
    nif: str = ""
    direccion: str = ""
    codigo_postal: str = ""
    ciudad: str = ""
    provincia: str = ""
    email: str = ""
    telefono: str = ""
    carpeta: str = ""
    creado_en: str = ""
    numero_facturas: int = 0  # Campo auxiliar para listados


@dataclass
class Producto:
    id: Optional[int] = None
    descripcion: str = ""
    precio: Decimal = Decimal("0.00")
    tipo_iva: Decimal = Decimal("21")
    activo: int = 1
    veces_usado: int = 1
    ultimo_uso: str = ""


@dataclass
class LineaFactura:
    id: Optional[int] = None
    factura_id: Optional[int] = None
    orden: int = 0
    concepto: str = ""
    cantidad: Decimal = Decimal("1")
    precio: Decimal = Decimal("0.00")
    descuento: Decimal = Decimal("0")
    tipo_iva: Decimal = Decimal("21")
    importe: Decimal = Decimal("0.00")


@dataclass
class Factura:
    id: Optional[int] = None
    numero: Optional[str] = None
    fecha: str = ""
    vencimiento: Optional[str] = None
    cliente_id: int = 0
    estado: str = "borrador"  # "borrador", "emitida", "cobrada"
    aplica_retencion: int = 0
    porcentaje_retencion: Decimal = Decimal("15")
    notas: str = ""
    snapshot_emisor: Optional[str] = None
    snapshot_cliente: Optional[str] = None
    base_total: Decimal = Decimal("0.00")
    iva_total: Decimal = Decimal("0.00")
    retencion_total: Decimal = Decimal("0.00")
    total: Decimal = Decimal("0.00")
    ruta_pdf: Optional[str] = None
    fecha_cobro: Optional[str] = None
    # Campos auxiliares
    cliente_nombre: Optional[str] = None
    lineas: List[LineaFactura] = field(default_factory=list)

