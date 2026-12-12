"""Generación de facturas en formato PDF con ReportLab."""

import json
import re
from decimal import Decimal
from pathlib import Path
from typing import Optional, Dict, Any, List

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import cm, mm
from reportlab.platypus import (
    SimpleDocTemplate,
    Paragraph,
    Spacer,
    Table,
    TableStyle,
    Image,
    KeepTogether,
)

from app.calculos import (
    calcular_totales,
    calcular_importe_linea,
    formato_moneda,
    formato_fecha,
    redondear,
)
from app.models import Factura, Emisor, Cliente, LineaFactura


def _cargar_logo(ruta_logo: str, max_ancho: float = 4.5 * cm, max_alto: float = 2.2 * cm) -> Optional[Image]:
    """Carga y escala una imagen de logotipo manteniendo su relación de aspecto."""
    if not ruta_logo:
        return None
    p = Path(ruta_logo)
    if not p.is_file():
        return None

    try:
        img = Image(str(p))
        ancho_orig = img.imageWidth
        alto_orig = img.imageHeight

        if ancho_orig <= 0 or alto_orig <= 0:
            return None

        escala = min(max_ancho / ancho_orig, max_alto / alto_orig, 1.0)
        img.drawWidth = ancho_orig * escala
        img.drawHeight = alto_orig * escala
        return img
    except Exception:
        return None


def generar_pdf_factura(
    factura: Factura,
    carpeta_base: Path,
    emisor_backup: Optional[Emisor] = None,
    cliente_backup: Optional[Cliente] = None,
    cliente_carpeta: Optional[str] = None,
) -> Path:
    """Genera el PDF de la factura y lo guarda en <carpeta_base>/Clientes/<carpeta_cliente>/<numero>.pdf.

    Los datos del emisor y del cliente se toman preferentemente de los snapshots
    almacenados en la factura (inmutabilidad).
    """
    # 1. Recuperar datos del emisor (desde snapshot o fallback)
    emisor_data: Dict[str, Any] = {}
    if factura.snapshot_emisor:
        try:
            emisor_data = json.loads(factura.snapshot_emisor)
        except Exception:
            pass
    if not emisor_data and emisor_backup:
        emisor_data = {
            "nombre": emisor_backup.nombre,
            "nif": emisor_backup.nif,
            "direccion": emisor_backup.direccion,
            "codigo_postal": emisor_backup.codigo_postal,
            "ciudad": emisor_backup.ciudad,
            "provincia": emisor_backup.provincia,
            "telefono": emisor_backup.telefono,
            "email": emisor_backup.email,
            "iban": emisor_backup.iban,
            "ruta_logo": emisor_backup.ruta_logo,
        }

    # 2. Recuperar datos del cliente (desde snapshot o fallback)
    cliente_data: Dict[str, Any] = {}
    if factura.snapshot_cliente:
        try:
            cliente_data = json.loads(factura.snapshot_cliente)
        except Exception:
            pass
    if not cliente_data and cliente_backup:
        cliente_data = {
            "nombre": cliente_backup.nombre,
            "tipo": cliente_backup.tipo,
            "nif": cliente_backup.nif,
            "direccion": cliente_backup.direccion,
            "codigo_postal": cliente_backup.codigo_postal,
            "ciudad": cliente_backup.ciudad,
            "provincia": cliente_backup.provincia,
            "email": cliente_backup.email,
            "telefono": cliente_backup.telefono,
            "carpeta": cliente_backup.carpeta,
        }

    # Determinar nombre de la carpeta del cliente
    nombre_carpeta_cli = cliente_data.get("carpeta") or cliente_carpeta or "General"
    carpeta_destino = carpeta_base / "Clientes" / nombre_carpeta_cli
    carpeta_destino.mkdir(parents=True, exist_ok=True)

    # Los números pueden llevar '/' u otros caracteres no válidos en nombres de archivo
    nombre_base = factura.numero or f"borrador_{factura.id or 0}"
    nombre_base = re.sub(r'[\\/:*?"<>|]', "-", nombre_base).strip() or "factura"
    nombre_archivo = f"{nombre_base}.pdf"
    ruta_pdf = carpeta_destino / nombre_archivo

    # 3. Construir el documento
    doc = SimpleDocTemplate(
        str(ruta_pdf),
        pagesize=A4,
        leftMargin=14 * mm,
        rightMargin=14 * mm,
        topMargin=15 * mm,
        bottomMargin=15 * mm,
    )

    styles = getSampleStyleSheet()

    # Estilos tipográficos
    color_primario = colors.HexColor("#1A365D")  # Azul oscuro profesional
    color_secundario = colors.HexColor("#2B6CB0")
    color_fondo_tabla = colors.HexColor("#F7FAFC")
    color_linea = colors.HexColor("#E2E8F0")

    estilo_titulo = ParagraphStyle(
        "DocTitulo",
        parent=styles["Normal"],
        fontName="Helvetica-Bold",
        fontSize=20,
        leading=24,
        textColor=color_primario,
    )
    estilo_subtitulo = ParagraphStyle(
        "DocSubtitulo",
        parent=styles["Normal"],
        fontName="Helvetica-Bold",
        fontSize=11,
        leading=14,
        textColor=color_secundario,
    )
    estilo_texto = ParagraphStyle(
        "DocTexto",
        parent=styles["Normal"],
        fontName="Helvetica",
        fontSize=9,
        leading=13,
        textColor=colors.HexColor("#2D3748"),
    )
    estilo_texto_negrita = ParagraphStyle(
        "DocTextoNegrita",
        parent=estilo_texto,
        fontName="Helvetica-Bold",
    )
    estilo_tabla_th = ParagraphStyle(
        "DocTablaTh",
        parent=styles["Normal"],
        fontName="Helvetica-Bold",
        fontSize=9,
        leading=11,
        textColor=colors.white,
    )
    estilo_tabla_td = ParagraphStyle(
        "DocTablaTd",
        parent=styles["Normal"],
        fontName="Helvetica",
        fontSize=8.5,
        leading=11,
        textColor=colors.HexColor("#1A202C"),
    )
    estilo_tabla_td_der = ParagraphStyle(
        "DocTablaTdDer",
        parent=estilo_tabla_td,
        alignment=2,  # Derecha
    )
    estilo_tabla_th_der = ParagraphStyle(
        "DocTablaThDer",
        parent=estilo_tabla_th,
        alignment=2,
    )

    elementos: List[Any] = []

    # 4. Cabecera: Emisor + Datos Factura
    logo_img = _cargar_logo(emisor_data.get("ruta_logo", ""))

    # Bloque datos emisor
    dir_emisor = emisor_data.get("direccion", "")
    cp_ciudad_emisor = f"{emisor_data.get('codigo_postal', '')} {emisor_data.get('ciudad', '')}".strip()
    if emisor_data.get("provincia"):
        cp_ciudad_emisor += f" ({emisor_data.get('provincia')})"
    contacto_emisor = f"Tel: {emisor_data.get('telefono', '')} | Email: {emisor_data.get('email', '')}".strip(" |")

    texto_emisor = f"""
    <b><font size="11" color="{color_primario.hexval()}">{emisor_data.get('nombre', '')}</font></b><br/>
    NIF: {emisor_data.get('nif', '')}<br/>
    {dir_emisor}<br/>
    {cp_ciudad_emisor}<br/>
    {contacto_emisor}
    """
    p_emisor = Paragraph(texto_emisor, estilo_texto)

    # Bloque número y fechas factura
    fecha_emision_es = formato_fecha(factura.fecha)
    fecha_venc_es = formato_fecha(factura.vencimiento or "")
    texto_factura_meta = f"""
    <b>FACTURA: {factura.numero or 'BORRADOR'}</b><br/>
    Fecha de emisión: {fecha_emision_es}<br/>
    """
    if fecha_venc_es:
        texto_factura_meta += f"Fecha de vencimiento: {fecha_venc_es}<br/>"

    p_factura_meta = Paragraph(texto_factura_meta, estilo_texto)

    if logo_img:
        fila_cabecera = [
            logo_img,
            p_emisor,
            p_factura_meta,
        ]
        col_widths = [4.5 * cm, 7.5 * cm, 6.2 * cm]
    else:
        fila_cabecera = [
            p_emisor,
            p_factura_meta,
        ]
        col_widths = [11.0 * cm, 7.2 * cm]

    tabla_cabecera = Table([fila_cabecera], colWidths=col_widths)
    tabla_cabecera.setStyle(
        TableStyle(
            [
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("TOPPADDING", (0, 0), (-1, -1), 0),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 0),
            ]
        )
    )
    elementos.append(tabla_cabecera)
    elementos.append(Spacer(1, 6 * mm))

    # 5. Bloque Datos del Cliente
    dir_cliente = cliente_data.get("direccion", "")
    cp_ciudad_cli = f"{cliente_data.get('codigo_postal', '')} {cliente_data.get('ciudad', '')}".strip()
    if cliente_data.get("provincia"):
        cp_ciudad_cli += f" ({cliente_data.get('provincia')})"
    nif_cli = cliente_data.get("nif", "")

    texto_cliente = f"""
    <b><font color="{color_secundario.hexval()}">DATOS DEL CLIENTE</font></b><br/>
    <b>{cliente_data.get('nombre', '')}</b><br/>
    {f'NIF/CIF: {nif_cli}<br/>' if nif_cli else ''}
    {f'{dir_cliente}<br/>' if dir_cliente else ''}
    {f'{cp_ciudad_cli}<br/>' if cp_ciudad_cli else ''}
    """
    p_cliente = Paragraph(texto_cliente, estilo_texto)
    tabla_cliente = Table([[p_cliente]], colWidths=[18.2 * cm])
    tabla_cliente.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), color_fondo_tabla),
                ("BOX", (0, 0), (-1, -1), 0.5, color_linea),
                ("TOPPADDING", (0, 0), (-1, -1), 6),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
                ("LEFTPADDING", (0, 0), (-1, -1), 8),
                ("RIGHTPADDING", (0, 0), (-1, -1), 8),
            ]
        )
    )
    elementos.append(tabla_cliente)
    elementos.append(Spacer(1, 6 * mm))

    # 6. Tabla de Líneas
    # Columnas: Concepto, Cantidad, Precio, Dto %, IVA %, Importe
    cabecera_lineas = [
        Paragraph("Concepto", estilo_tabla_th),
        Paragraph("Cantidad", estilo_tabla_th_der),
        Paragraph("Precio", estilo_tabla_th_der),
        Paragraph("Dto.", estilo_tabla_th_der),
        Paragraph("IVA", estilo_tabla_th_der),
        Paragraph("Importe", estilo_tabla_th_der),
    ]

    filas_lineas = [cabecera_lineas]
    for linea in factura.lineas:
        imp = calcular_importe_linea(linea.cantidad, linea.precio, linea.descuento)
        dto_txt = f"{linea.descuento} %" if linea.descuento > Decimal("0") else "-"
        filas_lineas.append(
            [
                Paragraph(linea.concepto, estilo_tabla_td),
                Paragraph(str(linea.cantidad), estilo_tabla_td_der),
                Paragraph(formato_moneda(linea.precio), estilo_tabla_td_der),
                Paragraph(dto_txt, estilo_tabla_td_der),
                Paragraph(f"{linea.tipo_iva} %", estilo_tabla_td_der),
                Paragraph(formato_moneda(imp), estilo_tabla_td_der),
            ]
        )

    # Anchos para sumar 18.2 cm
    col_w_lineas = [8.0 * cm, 1.8 * cm, 2.3 * cm, 1.7 * cm, 1.8 * cm, 2.6 * cm]
    tabla_lineas = Table(filas_lineas, colWidths=col_w_lineas, repeatRows=1)
    tabla_lineas.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), color_primario),
                ("ALIGN", (0, 0), (-1, -1), "LEFT"),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("TOPPADDING", (0, 0), (-1, -1), 4),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
                ("LINEBELOW", (0, 1), (-1, -1), 0.5, color_linea),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, color_fondo_tabla]),
            ]
        )
    )
    elementos.append(tabla_lineas)
    elementos.append(Spacer(1, 6 * mm))

    # 7. Totales y Desglose de IVA
    totales = calcular_totales(
        factura.lineas,
        aplica_retencion=bool(factura.aplica_retencion),
        porcentaje_retencion=factura.porcentaje_retencion,
    )

    # Tabla Desglose de IVA
    filas_iva = [
        [
            Paragraph("Tipo IVA", estilo_tabla_th),
            Paragraph("Base Imponible", estilo_tabla_th_der),
            Paragraph("Cuota IVA", estilo_tabla_th_der),
        ]
    ]
    for d in totales.desglose_iva:
        filas_iva.append(
            [
                Paragraph(f"{d.tipo_iva} %", estilo_tabla_td),
                Paragraph(formato_moneda(d.base), estilo_tabla_td_der),
                Paragraph(formato_moneda(d.cuota), estilo_tabla_td_der),
            ]
        )

    tabla_desglose_iva = Table(filas_iva, colWidths=[2.2 * cm, 3.2 * cm, 2.8 * cm])
    tabla_desglose_iva.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), color_secundario),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("TOPPADDING", (0, 0), (-1, -1), 3),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
                ("LINEBELOW", (0, 0), (-1, -1), 0.5, color_linea),
                ("BOX", (0, 0), (-1, -1), 0.5, color_linea),
            ]
        )
    )

    # Tabla Resumen de Totales
    filas_resumen_totales = [
        [Paragraph("Base imponible:", estilo_texto), Paragraph(formato_moneda(totales.base_total), estilo_tabla_td_der)],
        [Paragraph("IVA total:", estilo_texto), Paragraph(formato_moneda(totales.iva_total), estilo_tabla_td_der)],
    ]

    if factura.aplica_retencion and totales.retencion_total > Decimal("0"):
        porc_str = f"({factura.porcentaje_retencion} %)"
        filas_resumen_totales.append(
            [
                Paragraph(f"Retención IRPF {porc_str}:", estilo_texto),
                Paragraph(f"-{formato_moneda(totales.retencion_total)}", estilo_tabla_td_der),
            ]
        )

    estilo_total_label = ParagraphStyle(
        "TotalLabel",
        parent=estilo_texto_negrita,
        fontSize=11,
        textColor=color_primario,
    )
    estilo_total_val = ParagraphStyle(
        "TotalVal",
        parent=estilo_tabla_td_der,
        fontName="Helvetica-Bold",
        fontSize=11,
        textColor=color_primario,
    )
    filas_resumen_totales.append(
        [
            Paragraph("TOTAL A PAGAR:", estilo_total_label),
            Paragraph(formato_moneda(totales.total), estilo_total_val),
        ]
    )

    tabla_resumen = Table(filas_resumen_totales, colWidths=[4.5 * cm, 4.0 * cm])
    tabla_resumen.setStyle(
        TableStyle(
            [
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("TOPPADDING", (0, 0), (-1, -1), 3),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
                ("LINEABOVE", (0, -1), (-1, -1), 1, color_primario),
                ("BACKGROUND", (0, -1), (-1, -1), color_fondo_tabla),
            ]
        )
    )

    # Juntar Bloque Inferior: Izquierda (IBAN + Notas) / Derecha (Totales)
    bloque_pago_texto = ""
    iban = emisor_data.get("iban", "").strip()
    if iban:
        bloque_pago_texto += f"<b>Forma de pago:</b> Transferencia bancaria<br/><b>IBAN:</b> {iban}<br/>"

    notas = (factura.notas or "").strip()
    if notas:
        bloque_pago_texto += f"<br/><b>Notas:</b><br/>{notas}"

    p_pago_notas = Paragraph(bloque_pago_texto, estilo_texto)

    # Subtabla para la derecha: Desglose IVA + Espacio + Resumen
    tabla_derecha = Table(
        [
            [tabla_desglose_iva],
            [Spacer(1, 3 * mm)],
            [tabla_resumen],
        ],
        colWidths=[8.5 * cm],
    )
    tabla_derecha.setStyle(
        TableStyle(
            [
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("ALIGN", (0, 0), (-1, -1), "RIGHT"),
                ("TOPPADDING", (0, 0), (-1, -1), 0),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 0),
            ]
        )
    )

    tabla_pie = Table(
        [[p_pago_notas, tabla_derecha]],
        colWidths=[9.2 * cm, 9.0 * cm],
    )
    tabla_pie.setStyle(
        TableStyle(
            [
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("TOPPADDING", (0, 0), (-1, -1), 0),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 0),
            ]
        )
    )

    elementos.append(KeepTogether([tabla_pie]))

    # Generar el documento PDF
    doc.build(elementos)
    return ruta_pdf

