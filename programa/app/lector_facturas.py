"""Lee una factura en PDF y extrae los datos principales para rellenar un gasto.

Funciona con PDF que tienen texto (los que envían las empresas por email o se
descargan de una web). Un PDF escaneado o una foto no tienen texto que leer.
"""

import re
import sys
import unicodedata
from dataclasses import dataclass, field
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path
from typing import List, Optional, Tuple


def _importar_pypdf():
    try:
        import pypdf  # noqa
    except ImportError:
        vendor = Path(__file__).resolve().parent / "_vendor"
        if str(vendor) not in sys.path:
            sys.path.insert(0, str(vendor))
        import pypdf  # noqa
    return pypdf


@dataclass
class DatosLeidos:
    fecha: str = ""            # YYYY-MM-DD
    proveedor: str = ""
    nif: str = ""
    numero: str = ""
    base: Optional[Decimal] = None
    tipo_iva: Optional[Decimal] = None
    iva: Optional[Decimal] = None
    retencion_pct: Optional[Decimal] = None
    total: Optional[Decimal] = None
    categoria: str = ""
    concepto: str = ""
    sin_texto: bool = False
    avisos: List[str] = field(default_factory=list)


# ---------------------------------------------------------------- utilidades

def _sin_tildes(t: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", t) if unicodedata.category(c) != "Mn")


def extraer_texto_pdf(ruta: Path, max_paginas: int = 4) -> str:
    pypdf = _importar_pypdf()
    lector = pypdf.PdfReader(str(ruta))
    if lector.is_encrypted:
        try:
            lector.decrypt("")
        except Exception:
            pass
    partes = []
    for pagina in lector.pages[:max_paginas]:
        try:
            partes.append(pagina.extract_text() or "")
        except Exception:
            pass
    return "\n".join(partes)


_IMPORTE = r"-?\d{1,3}(?:[.\s]\d{3})*,\d{2}|-?\d+,\d{2}|-?\d{1,3}(?:,\d{3})*\.\d{2}|-?\d+\.\d{2}"
RE_IMPORTE = re.compile(rf"(?<![\d.,])({_IMPORTE})(?![\d])")


def _a_decimal(txt: str) -> Optional[Decimal]:
    t = txt.replace(" ", "").replace(" ", "")
    if re.search(r",\d{2}$", t):
        t = t.replace(".", "").replace(",", ".")
    else:
        t = t.replace(",", "")
    try:
        return Decimal(t)
    except Exception:
        return None


def _importes(linea: str) -> List[Decimal]:
    # quitar porcentajes ("21,00 %") para no confundirlos con importes
    linea = re.sub(r"\d+(?:[.,]\d+)?\s*%", " ", linea)
    out = []
    for m in RE_IMPORTE.finditer(linea):
        d = _a_decimal(m.group(1))
        if d is not None:
            out.append(d)
    return out


def _redondear(d: Decimal) -> Decimal:
    return d.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


# ---------------------------------------------------------------- fechas

MESES = {"enero": 1, "febrero": 2, "marzo": 3, "abril": 4, "mayo": 5, "junio": 6, "julio": 7,
         "agosto": 8, "septiembre": 9, "setiembre": 9, "octubre": 10, "noviembre": 11, "diciembre": 12,
         "ene": 1, "feb": 2, "mar": 3, "abr": 4, "may": 5, "jun": 6, "jul": 7, "ago": 8,
         "sep": 9, "sept": 9, "oct": 10, "nov": 11, "dic": 12,
         "january": 1, "february": 2, "march": 3, "april": 4, "june": 6, "july": 7,
         "august": 8, "september": 9, "october": 10, "november": 11, "december": 12}

RE_FECHA_NUM = re.compile(r"(?<!\d)(\d{1,2})[/\-.](\d{1,2})[/\-.](\d{4}|\d{2})(?!\d)")
RE_FECHA_ISO = re.compile(r"(?<!\d)(\d{4})-(\d{2})-(\d{2})(?!\d)")
RE_FECHA_TXT = re.compile(r"(?<!\d)(\d{1,2})\s*(?:de\s+)?([a-z]{3,10})\.?\s*(?:de\s+|,\s*)?(\d{4})")


def _fechas(linea: str) -> List[str]:
    res = []
    for d, m, a in RE_FECHA_NUM.findall(linea):
        a = int(a) + (2000 if len(a) == 2 else 0)
        res.append((a, int(m), int(d)))
    for a, m, d in RE_FECHA_ISO.findall(linea):
        res.append((int(a), int(m), int(d)))
    for d, mes, a in RE_FECHA_TXT.findall(_sin_tildes(linea.lower())):
        if mes in MESES:
            res.append((int(a), MESES[mes], int(d)))
    ok = []
    for a, m, d in res:
        if 2000 <= a <= 2100 and 1 <= m <= 12 and 1 <= d <= 31:
            ok.append(f"{a:04d}-{m:02d}-{d:02d}")
    return ok


# ---------------------------------------------------------------- NIF / CIF

RE_NIF = re.compile(r"(?<![A-Z0-9])(?:ES)?([ABCDEFGHJNPQRSUVW][-\s]?\d{7}[-\s]?[0-9A-J]|\d{8}[-\s]?[A-Z]|[XYZ][-\s]?\d{7}[-\s]?[A-Z])(?![A-Z0-9])")


def _limpiar_nif(n: str) -> str:
    return re.sub(r"[-\s]", "", n.upper())


# ---------------------------------------------------------------- categorías

PALABRAS_CATEGORIA = [
    ("Publicidad", ["google ads", "google ireland", "meta platforms", "facebook", "instagram", "publicidad", "anuncio"]),
    ("Web y dominio", ["dominio", "hosting", "ionos", "hostinger", "wordpress", "squarespace", "wix", "godaddy", "dinahosting", "raiola", "servidor web"]),
    ("Marcos y enmarcado", ["enmarc", "marco", "moldura", "paspart"]),
    ("Material de pintura", ["bellas artes", "oleo", "lienzo", "pincel", "pintura", "acuarela", "pastel", "carboncillo", "winsor", "titan", "schmincke", "artemiranda", "totenart", "barna art"]),
    ("Envíos y mensajería", ["correos", "seur", "mrw", "dhl", "gls", "nacex", "ups", "fedex", "envio", "mensajer", "paqueter"]),
    ("Suministros (luz, internet, teléfono)", ["iberdrola", "endesa", "naturgy", "repsol luz", "holaluz", "movistar", "telefonica", "vodafone", "orange", "digi", "masmovil", "yoigo", "pepephone", "o2 ", "fibra", "electricidad", "energia"]),
    ("Cuota de autónomos", ["tesoreria general", "seguridad social", "reta", "tgss"]),
    ("Gestoría y asesoría", ["gestoria", "asesor", "asesoria", "contable"]),
    ("Formación", ["curso", "formacion", "taller", "masterclass", "domestika", "udemy"]),
    ("Transporte y desplazamientos", ["renfe", "gasolin", "carburante", "cepsa", "repsol", "bp ", "galp", "parking", "aparcamiento", "taxi", "cabify", "uber", "peaje", "metrovalencia", "emt"]),
    ("Equipos y herramientas", ["ordenador", "impresora", "camara", "foco", "caballete", "pccomponentes", "mediamarkt", "apple", "adobe", "software", "licencia"]),
]


def adivinar_categoria(texto: str) -> str:
    t = " " + _sin_tildes(texto.lower()) + " "
    for categoria, palabras in PALABRAS_CATEGORIA:
        if any(p in t for p in palabras):
            return categoria
    return ""


# ---------------------------------------------------------------- análisis

RE_FORMA_SOCIAL = re.compile(r"\b(S\.?\s?L\.?\s?U?\.?|S\.?\s?A\.?\s?U?\.?|S\.?\s?L\.?\s?L\.?|S\.?\s?COOP\.?|C\.?\s?B\.?|LTD\.?|LIMITED|GMBH|INC\.?|B\.?V\.?)\s*$", re.I)


def analizar_texto(texto: str, mi_nif: str = "", mi_nombre: str = "") -> DatosLeidos:
    d = DatosLeidos()
    lineas = [re.sub(r"[ \t ]+", " ", l).strip() for l in texto.splitlines()]
    lineas = [l for l in lineas if l]
    if not lineas or len(re.sub(r"\s", "", texto)) < 20:
        d.sin_texto = True
        return d
    bajas = [_sin_tildes(l.lower()) for l in lineas]
    mi_nif = _limpiar_nif(mi_nif or "")
    mi_nombre_n = _sin_tildes((mi_nombre or "").lower()).strip()

    # --- NIF del proveedor (el primero que no sea el mío)
    nif_linea = -1
    for i, l in enumerate(lineas):
        for m in RE_NIF.finditer(l.upper()):
            n = _limpiar_nif(m.group(1))
            if n and n != mi_nif:
                d.nif, nif_linea = n, i
                break
        if d.nif:
            break

    if not d.nif:  # NIF/VAT extranjero con etiqueta (p. ej. "VAT: IE6388047V")
        for i, l in enumerate(lineas):
            m = re.search(r"(?i)\b(?:vat|nif|cif|tax id)\b[^A-Z0-9]{0,6}([A-Z]{2}[A-Z0-9]{6,12})\b", l)
            if m and _limpiar_nif(m.group(1)) != mi_nif:
                d.nif, nif_linea = _limpiar_nif(m.group(1)), i
                break

    # --- Proveedor
    def es_mia(l):
        b = _sin_tildes(l.lower())
        return (mi_nombre_n and mi_nombre_n[:15] in b) or (mi_nif and mi_nif in _limpiar_nif(l))

    candidato = ""
    for l in lineas[:25]:
        if RE_FORMA_SOCIAL.search(l) and not es_mia(l) and len(l) <= 70:
            candidato = l
            break
    if not candidato and nif_linea >= 0:
        # línea anterior al NIF suele ser el nombre
        for j in range(nif_linea, max(-1, nif_linea - 4), -1):
            l = lineas[j]
            limpio = RE_NIF.sub("", l.upper()).strip(" :-").strip()
            if limpio and not re.search(r"\d{3,}", limpio) and not es_mia(l) and \
                    not re.match(r"(?i)^(nif|cif|n\.?i\.?f|c\.?i\.?f|vat|dni)\b", limpio) and len(limpio) > 2:
                candidato = l if j != nif_linea else limpio
                break
    if not candidato:
        for l in lineas[:6]:
            b = _sin_tildes(l.lower())
            if len(l) > 2 and not es_mia(l) and not any(k in b for k in ("factura", "invoice", "fecha", "pagina", "ticket")) \
                    and not re.search(r"\d{4,}", l):
                candidato = l
                break
    candidato = re.sub(r"(?i)\b(nif|cif|vat)\b.*$", "", candidato).strip(" :-,")
    d.proveedor = candidato[:60]

    # --- Número de factura
    pat_num = re.compile(
        r"(?i)(?:n[º°o]\.?\s*(?:de\s*)?factura|factura\s*(?:n[º°o]\.?|num(?:ero)?\.?|#)|num(?:ero)?\.?\s*(?:de\s*)?factura|invoice\s*(?:no\.?|number|#|n[º°o])|factura|invoice)\s*[:#]?\s*([A-Z0-9][A-Z0-9\-/._]{2,24})"
    )
    for l in lineas:
        m = pat_num.search(l)
        if m:
            cand = m.group(1).strip("._-/")
            if re.search(r"\d", cand) and not _fechas(cand) and _limpiar_nif(cand) != d.nif:
                d.numero = cand
                break

    # --- Fecha (la que acompaña a "fecha" / "fecha factura"; si no, la primera)
    for prioridad in (r"fecha\s*(de\s*)?(factura|emision|expedicion)|invoice date|date of issue",
                      r"\bfecha\b|\bdate\b", None):
        for i, b in enumerate(bajas):
            if prioridad and not re.search(prioridad, b):
                continue
            if prioridad and "venc" in b:
                continue
            fs = _fechas(lineas[i]) or (_fechas(lineas[i + 1]) if prioridad and i + 1 < len(lineas) else [])
            if fs:
                d.fecha = fs[0]
                break
        if d.fecha:
            break

    # --- Importes
    def buscar(patron: str, excluir: str = "", tomar="ultimo") -> Optional[Decimal]:
        for i, b in enumerate(bajas):
            if re.search(patron, b) and not (excluir and re.search(excluir, b)):
                vals = _importes(lineas[i])
                if not vals and i + 1 < len(lineas):
                    vals = _importes(lineas[i + 1])
                if vals:
                    return max(vals) if tomar == "max" else vals[-1]
        return None

    d.total = (buscar(r"total\s*(a\s*pagar|factura|importe|eur|€)|importe\s*total|total\s*\(?(eur|€)|amount\s*due|total\s*due")
               or buscar(r"\btotal\b", excluir=r"sub\s*total|base|iva|i\.v\.a|impuesto|tax", tomar="max"))
    d.base = buscar(r"base\s*imponible|base\s*impon|subtotal|sub\s*total|neto|importe\s*sin\s*iva|total\s*sin\s*iva|net amount|taxable")

    # tipo de IVA
    for b in bajas:
        if re.search(r"iva|i\.v\.a|vat|impuesto", b):
            m = re.search(r"(\d{1,2})(?:[.,]0+)?\s*%", b)
            if m and int(m.group(1)) in (0, 4, 5, 10, 21):
                d.tipo_iva = Decimal(m.group(1))
                break
    d.iva = buscar(r"cuota\s*(de\s*)?iva|total\s*iva|importe\s*iva|\biva\b|i\.v\.a|\bvat\b", excluir=r"base|sin\s*iva|incluido|total\s*(a\s*pagar|factura)")

    # retención IRPF
    for b in bajas:
        if re.search(r"irpf|retencion", b):
            m = re.search(r"(\d{1,2})(?:[.,]0+)?\s*%", b)
            if m:
                d.retencion_pct = Decimal(m.group(1))
                break

    # --- Cuadrar los importes
    ret = d.retencion_pct or Decimal("0")
    if d.base and d.total and d.tipo_iva is None and d.base > 0:
        ratio = (d.total / d.base - 1) * 100 + ret
        for t in (21, 10, 4, 0):
            if abs(ratio - t) < Decimal("0.6"):
                d.tipo_iva = Decimal(t)
                break
    if d.base is None and d.total is not None:
        if d.iva is not None and Decimal("0") < d.iva < d.total and not ret:
            d.base = _redondear(d.total - d.iva)
        else:
            if d.tipo_iva is None:
                d.avisos.append("No se ha encontrado el % de IVA: se ha supuesto 21 %.")
                d.tipo_iva = Decimal("21")
            d.base = _redondear(d.total / (1 + (d.tipo_iva - ret) / 100))
    if d.tipo_iva is None and d.base:
        d.tipo_iva = Decimal("21")
        d.avisos.append("No se ha encontrado el % de IVA: se ha supuesto 21 %.")
    if d.base and d.total and d.tipo_iva is not None:
        esperado = _redondear(d.base * (1 + (d.tipo_iva - ret) / 100))
        if abs(esperado - d.total) > Decimal("0.05"):
            d.avisos.append(
                f"Los importes no cuadran del todo (base {d.base} € → total calculado {esperado} €, "
                f"en la factura {d.total} €). Revíselos."
            )

    # --- Categoría y concepto
    d.categoria = adivinar_categoria(d.proveedor + " " + texto[:3000])
    def _limpiar_concepto(l):
        l = RE_IMPORTE.sub("", l)
        l = re.sub(r"(\s+\d+([.,]\d+)?)+\s*$", "", l)  # cantidades sueltas al final
        return l.strip(" -:€")
    for i, b in enumerate(bajas):
        m = re.search(r"\b(concepto|descripcion|description|detalle|articulo)\b\s*:?\s*(.*)$", b)
        if m:
            candidatos = []
            resto = lineas[i][len(lineas[i]) - len(m.group(2)):] if m.group(2) else ""
            if resto and not re.search(r"(?i)cant|precio|importe|qty|price|amount", resto):
                candidatos.append(resto)
            candidatos += lineas[i + 1:i + 4]
            for l in candidatos:
                bl = _sin_tildes(l.lower())
                if re.search(r"total|base|iva|vat|subtotal", bl):
                    continue
                limpio = _limpiar_concepto(l)
                if len(limpio) > 3 and not re.fullmatch(r"[\d\s.,%€x]+", limpio):
                    d.concepto = limpio[:80]
                    break
            break

    for campo, nombre in (("fecha", "la fecha"), ("proveedor", "el proveedor"), ("total", "el total")):
        if not getattr(d, campo):
            d.avisos.append(f"No se ha encontrado {nombre}.")
    return d


def leer_factura(ruta: Path, mi_nif: str = "", mi_nombre: str = "") -> DatosLeidos:
    ruta = Path(ruta)
    if ruta.suffix.lower() != ".pdf":
        d = DatosLeidos(sin_texto=True)
        d.avisos.append("Solo se pueden leer automáticamente archivos PDF. Rellene los datos a mano.")
        return d
    try:
        texto = extraer_texto_pdf(ruta)
    except Exception as e:
        d = DatosLeidos(sin_texto=True)
        d.avisos.append(f"No se ha podido abrir el PDF ({e}).")
        return d
    d = analizar_texto(texto, mi_nif=mi_nif, mi_nombre=mi_nombre)
    if d.sin_texto and not d.avisos:
        d.avisos.append("El PDF no tiene texto (parece escaneado o una foto): rellene los datos a mano.")
    return d
