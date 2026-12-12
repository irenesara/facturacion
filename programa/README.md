# Programa de Facturación para Autónomos (Escritorio, Python)

Aplicación de escritorio en Python para Windows (multiplataforma) diseñada para la gestión integral de facturación de autónomos y pequeños negocios.

## 🚀 Cómo abrir el programa

Puede abrir la aplicación de cualquiera de las siguientes formas:

1. **Desde el Escritorio de Windows (Recomendado):**
   - Haga doble clic en el acceso directo **`Facturación.lnk`** que se ha creado en su Escritorio.
   - *(Si necesita regenerar el acceso directo en cualquier momento, ejecute `python crear_acceso_directo.py`)*.

2. **Haciendo doble clic en el lanzador:**
   - En esta carpeta, haga doble clic en **`Iniciar_Facturacion.bat`**.

3. **Desde la terminal o consola de comandos:**
   ```bash
   python main.py
   ```

---

## 🛠️ Requisitos e instalación

- **Python 3.10 o superior**
- Dependencia externa requerida: `reportlab`

Para instalar las dependencias:
```bash
pip install -r requirements.txt
```

---

## 📂 Estructura del proyecto

```
PROGRAMA DE FACTURACIÓN/
├── main.py                     # Punto de entrada de la aplicación
├── requirements.txt            # Dependencias (reportlab)
├── Iniciar_Facturacion.bat     # Lanzador para Windows
├── crear_acceso_directo.py     # Utilidad para crear el acceso directo en el Escritorio
├── config.json                 # Configuración de ruta base
├── app/
│   ├── config.py               # Gestión de ruta base y configuración
│   ├── db.py                   # Conexión SQLite, esquemas y operaciones
│   ├── models.py               # Dataclasses (Emisor, Cliente, Producto, Factura, LineaFactura)
│   ├── calculos.py             # Cálculos de bases, IVA, IRPF con Decimal y formateo
│   ├── numeracion.py           # Numeración correlativa AAAA-NNNN y regla no decreciente
│   ├── carpetas.py             # Sanitización y gestión de carpetas de clientes en disco
│   ├── pdf.py                  # Generación de PDF profesional con ReportLab
│   └── ui/
│       ├── ventana_principal.py# Ventana con menú y pestañas
│       ├── mis_datos.py        # Configuración del emisor, logo y carpeta base
│       ├── clientes.py         # Pestaña y diálogo de clientes
│       ├── productos.py        # Pestaña y catálogo de productos/servicios
│       └── facturas.py         # Pestaña de facturas, filtros, resumen trimestral y editor
└── tests/
    ├── test_calculos.py        # Pruebas de cálculos monetarios y formateo
    ├── test_numeracion.py      # Pruebas de numeración anual y fechas no decrecientes
    ├── test_carpetas.py        # Pruebas de nombres de carpeta y ordenación alfabética
    ├── test_pdf_y_flujo.py     # Pruebas de generación de PDF y snapshots
    └── test_criterios_aceptacion.py # Verificación exhaustiva de los 12 criterios del SPEC
```

---

## 💼 Características principales

- **Primer arranque asistido:** Si no hay datos de emisor configurados, se abre automáticamente la ventana "Mis datos" para ingresar Nombre, NIF y Dirección obligatorios.
- **Gestión de clientes:**
  - Creación automática de carpeta en disco por cliente (`<carpeta_base>/Clientes/<nombre>/`).
  - Sanitización estricta de nombres para nombres de carpeta válidos en Windows.
  - Orden alfabético natural insensible a mayúsculas y acentos (`Álvarez` se ordena con la A).
  - Apertura directa de la carpeta del cliente en el Explorador de archivos con un solo clic.
- **Catálogo y autocompletado predictivo (CAMBIO 01):**
  - Factura como **plantilla libre**: ya no es obligatorio crear clientes ni productos antes de facturar. Se puede escribir libremente en el editor.
  - Al escribir el nombre del cliente o el concepto, aparece una lista desplegable con coincidencias previas (búsqueda insensible a mayúsculas y acentos).
  - Al elegir una sugerencia de concepto, se propone su **último precio** y su **IVA**, seleccionando el precio para poder sobrescribirlo de inmediato.
  - Al emitir, los conceptos nuevos se guardan automáticamente en el historial de **"Conceptos guardados"**, y los existentes actualizan su último precio y contador de uso.
  - Al escribir un cliente nuevo en la factura, se crea automáticamente su ficha y carpeta en disco al emitir o guardar borrador. Si se modifica un cliente existente, el sistema pregunta si desea actualizar su ficha.
- **Editor y emisión de facturas:**
  - Selección de cliente con asignación automática de retención según tipo (empresa = retención activada, particular = desactivada).
  - Adición de productos desde catálogo o líneas libres personalizadas.
  - Reordenación de líneas (subir / bajar).
  - Recálculo en tiempo real de bases, cuotas de IVA por tipo, retención y total.
  - **Inmutabilidad:** Al emitir se congelan los snapshots de emisor y cliente, se asigna número correlativo (`AAAA-NNNN`) y se genera el archivo PDF en la carpeta del cliente. Una factura emitida no puede ser alterada ni eliminada.
  - Validación de fechas no decrecientes por año.
  - Estados: `borrador` ➔ `emitida` ➔ `cobrada` (con fecha de cobro y opción de revertir cobro).
- **Resumen trimestral:**
  - Consulta automática por trimestre (T1, T2, T3, T4) y año.
  - Suma de base imponible, desglose exacto de IVA repercutido por cada tipo, retenciones y total facturado.
- **Generación de PDF profesional:**
  - Formato A4 con diseño limpio, cabecera con logotipo, datos de facturación, desglose tributario, datos bancarios (IBAN) y notas.

---

## 🧪 Pruebas automatizadas

Para ejecutar todas las pruebas unitarias y de integración:
```bash
python -m unittest
```

