# Facturación

Programa gratuito para Windows y Mac para autónomos: facturas en PDF, ingresos con el IVA separado por tipos, gastos leídos desde PDF y hoja de cuentas trimestral exportable a Excel.

## Contenido

| Carpeta / archivo | Qué es |
|---|---|
| `index.html` | La página web con los botones de descarga (GitHub Pages) |
| `img/` | Capturas del programa (con datos inventados) |
| `programa/` | El código del programa |
| `.github/workflows/crear-programas.yml` | Receta para que GitHub fabrique las versiones de Windows y Mac |

## Cómo se publican las descargas

Cada vez que se suben cambios en `programa/`, GitHub (pestaña **Actions**) fabrica:

- `Facturacion.exe` para Windows
- `Facturacion-Mac-AppleSilicon.zip` para Mac con chip Apple
- `Facturacion-Mac-Intel.zip` para Mac con procesador Intel

y los publica en **Releases**. Los botones de la página apuntan siempre a la última versión.

## Aviso

Este programa no está adaptado a VERI\*FACTU. Los cálculos de IVA y beneficio son orientativos. Se ofrece tal cual, sin garantía.
