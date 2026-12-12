"""Módulo de cálculos monetarios y formateo según las reglas de negocio."""

from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal, ROUND_HALF_UP
from typing import List, Dict, Union

DOS_DECIMALES = Decimal("0.01")


def redondear(val: Union[Decimal, int, str]) -> Decimal:
    """Redondea un valor a 2 decimales usando ROUND_HALF_UP."""
    if not isinstance(val, Decimal):
        val = Decimal(str(val))
    return val.quantize(DOS_DECIMALES, rounding=ROUND_HALF_UP)


def calcular_importe_linea(
    cantidad: Union[Decimal, str, int],
    precio: Union[Decimal, str, int],
    descuento: Union[Decimal, str, int] = Decimal("0"),
) -> Decimal:
    """Calcula el importe de una línea: redondear(cantidad × precio × (1 − descuento/100))."""
    c = Decimal(str(cantidad))
    p = Decimal(str(precio))
    d = Decimal(str(descuento))

    factor_descuento = Decimal("1") - (d / Decimal("100"))
    subtotal = c * p * factor_descuento
    return redondear(subtotal)


@dataclass
class DesgloseIVA:
    tipo_iva: Decimal
    base: Decimal
    cuota: Decimal


@dataclass
class TotalesFactura:
    desglose_iva: List[DesgloseIVA]
    base_total: Decimal
    iva_total: Decimal
    retencion_total: Decimal
    total: Decimal


def calcular_totales(
    lineas: list,
    aplica_retencion: bool,
    porcentaje_retencion: Union[Decimal, str, int] = Decimal("15"),
) -> TotalesFactura:
    """Calcula las bases agrupadas por IVA, cuotas de IVA, retención y total.

    - Cada línea tiene cantidad, precio, descuento y tipo_iva.
    - Las bases se agrupan por tipo de IVA: base[tipo] = Σ importe_linea
    - cuota_iva[tipo] = redondear(base[tipo] × tipo/100)
    - base_total = Σ base[tipo], iva_total = Σ cuota_iva[tipo]
    - retencion = redondear(base_total × porcentaje_retencion/100) si aplica_retencion; sino 0
    - total = base_total + iva_total − retencion
    """
    porc_ret = Decimal(str(porcentaje_retencion))

    # Agrupar bases por tipo de IVA
    bases_por_tipo: Dict[Decimal, Decimal] = {}

    for linea in lineas:
        # Extraer campos independientemente de si es LineaFactura o dict
        if hasattr(linea, "cantidad"):
            cant = linea.cantidad
            prec = linea.precio
            dto = linea.descuento
            tipo = linea.tipo_iva
        else:
            cant = linea["cantidad"]
            prec = linea["precio"]
            dto = linea.get("descuento", 0)
            tipo = linea["tipo_iva"]

        imp_linea = calcular_importe_linea(cant, prec, dto)
        tipo_dec = Decimal(str(tipo))

        bases_por_tipo[tipo_dec] = bases_por_tipo.get(tipo_dec, Decimal("0.00")) + imp_linea

    # Ordenar por tipo de IVA descendente (ej. 21%, 10%, 4%, 0%)
    tipos_ordenados = sorted(bases_por_tipo.keys(), reverse=True)

    desglose: List[DesgloseIVA] = []
    base_total = Decimal("0.00")
    iva_total = Decimal("0.00")

    for tipo in tipos_ordenados:
        base_tipo = redondear(bases_por_tipo[tipo])
        cuota_tipo = redondear(base_tipo * (tipo / Decimal("100")))
        desglose.append(DesgloseIVA(tipo_iva=tipo, base=base_tipo, cuota=cuota_tipo))
        base_total += base_tipo
        iva_total += cuota_tipo

    base_total = redondear(base_total)
    iva_total = redondear(iva_total)

    if aplica_retencion and porc_ret > Decimal("0"):
        retencion_total = redondear(base_total * (porc_ret / Decimal("100")))
    else:
        retencion_total = Decimal("0.00")

    total = redondear(base_total + iva_total - retencion_total)

    return TotalesFactura(
        desglose_iva=desglose,
        base_total=base_total,
        iva_total=iva_total,
        retencion_total=retencion_total,
        total=total,
    )


def formato_moneda(val: Union[Decimal, str, int, None]) -> str:
    """Formatea un Decimal como moneda española: 1.234,56 €."""
    if val is None:
        return "0,00 €"
    if not isinstance(val, Decimal):
        val = Decimal(str(val))
    val = redondear(val)

    # Manejar signo negativo
    es_negativo = val < Decimal("0")
    val_abs = abs(val)

    # Formato con coma como millar y punto como decimal en Python
    formateado = f"{val_abs:,.2f}"
    # Intercambiar separadores para formato español: punto millar, coma decimal
    formateado_es = formateado.replace(",", "X").replace(".", ",").replace("X", ".")

    signo = "-" if es_negativo else ""
    return f"{signo}{formateado_es} €"


def formato_fecha(fecha_str: str) -> str:
    """Convierte fecha YYYY-MM-DD a DD/MM/AAAA. Si ya es DD/MM/AAAA la devuelve igual."""
    if not fecha_str:
        return ""
    fecha_str = fecha_str.strip()
    try:
        if "-" in fecha_str:
            dt = datetime.strptime(fecha_str, "%Y-%m-%d")
            return dt.strftime("%d/%m/%Y")
        elif "/" in fecha_str:
            partes = fecha_str.split("/")
            if len(partes) == 3 and len(partes[0]) == 4:
                dt = datetime.strptime(fecha_str, "%Y/%m/%d")
                return dt.strftime("%d/%m/%Y")
            return fecha_str
    except Exception:
        pass
    return fecha_str


def parse_fecha(fecha_str: str) -> str:
    """Normaliza cualquier fecha introducida a YYYY-MM-DD.

    Acepta DD/MM/YYYY, DD-MM-YYYY, YYYY-MM-DD.
    Lanza ValueError si el formato no es válido.
    """
    if not fecha_str or not fecha_str.strip():
        raise ValueError("La fecha no puede estar vacía.")
    fecha_str = fecha_str.strip()

    formatos = ["%d/%m/%Y", "%d-%m-%Y", "%Y-%m-%d", "%d/%m/%y", "%d-%m-%y"]
    for fmt in formatos:
        try:
            dt = datetime.strptime(fecha_str, fmt)
            # Asegurar año con 4 dígitos
            if dt.year < 100:
                dt = dt.replace(year=dt.year + 2000)
            return dt.strftime("%Y-%m-%d")
        except ValueError:
            continue
    raise ValueError(f"Formato de fecha inválido: '{fecha_str}'. Use dd/mm/aaaa.")

