# Auditoría Para La Primera Taxonomía Global

## Fecha y estado

- **Fecha:** 2026-09-13.
- **Base revisada:** base Docker actual.
- **Estado:** solo auditoría; no se modificaron categorías ni productos.

## Datos encontrados

- Cuentas administradoras: 1.
- Categorías locales: 5.
- Categorías locales con subcategorías: 0.
- Categorías globales: 0.
- Productos maestros: 34.
- Productos tenant vinculados al catálogo maestro: 30.
- Productos tenant con categoría: 4.
- Productos tenant sin categoría: 62.

## Categorías locales actuales

| Cuenta | Categoría actual | Productos | Observación |
|---|---|---:|---|
| Ferretería Unión | `Catalizadores` | 0 | Parece una categoría operativa especial; revisar si debe ser global o quedar local por su regla de stock. |
| Ferretería Unión | `alicate` | 1 | Normalizar nombre y decidir si será categoría o subcategoría de herramientas. |
| Ferretería Unión | `barnices` | 1 | Candidato a categoría global de pinturas/acabados. |
| Ferretería Unión | `complementos automotivps` | 1 | Tiene probable error tipográfico; no corregir automáticamente. |
| Ferretería Unión | `primers` | 1 | Candidato a subcategoría de pinturas/preparación de superficies. |

## Conclusiones

1. La base actual no contiene una taxonomía suficientemente completa para construir automáticamente toda la clasificación de la primera importación.
2. Solo hay cuatro productos categorizados, por lo que todavía no conviene ejecutar una sincronización masiva.
3. La mayoría de los productos requieren clasificación desde la nueva plantilla global.
4. `Catalizadores` debe revisarse con cuidado porque tiene significado operativo (`tipo_uso`) y no debe convertirse automáticamente en una categoría global común.
5. `complementos automotivps` necesita decisión humana antes de normalizarse.

## Propuesta de trabajo para la primera importación

Preparar la taxonomía global directamente desde el catálogo de productos, usando códigos estables:

```text
HERR       Herramientas
HERR-MAN   Herramientas / Manuales
PINT       Pinturas y acabados
PINT-BAR   Pinturas y acabados / Barnices
PINT-PRI   Pinturas y acabados / Primers
AUTO       Automotriz
AUTO-COMP  Automotriz / Complementos
CAT        Catalizadores (revisión especial)
```

Esta propuesta es un borrador, no se importó. Los códigos y nombres deben ser aprobados antes de cargar la plantilla.

## Siguiente paso recomendado

1. Revisar el catálogo de 34 productos y agruparlos en una hoja de trabajo.
2. Aprobar nombres y códigos globales.
3. Completar `plantilla_categorias_globales.xlsx`.
4. Importar primero la taxonomía en staging.
5. Importar/clasificar productos maestros usando los códigos globales.
6. Ejecutar `/catalog/categorias-globales/sincronizar` con `aplicar=false`.
7. Revisar conflictos y excepciones.
8. Ejecutar la sincronización real solo después de aprobar el reporte.

## Revisión de productos maestros

La base actual contiene numerosos registros `QA...` creados por pruebas automatizadas. No deben entrar en la primera clasificación comercial.

| Producto | Propuesta preliminar | Confianza |
|---|---|---|
| `alicate` | `HERR` / `HERR-MAN` Herramientas / Manuales | Media |
| `Tornillo QA` | Ferretería / Fijaciones | Baja; registro de prueba |
| `masas rapida` | Pinturas y acabados / Masillas | Media |
| `sulfacer` | Automotriz / Primers o Pinturas y acabados / Primers | Baja; requiere confirmación |
| `8937` marca Sherwin Williams | Pendiente de identificar por nombre comercial | Baja |

Los siguientes nombres se consideran datos de pruebas y deben excluirse o limpiarse antes de una importación comercial:

- `QA8_*`.
- `QACIN_*`.
- Registros duplicados de `masas rapida` y productos `ImpComun`/`ImpNuevo`.

No se asignaron códigos automáticamente porque la información actual no es suficiente para clasificar de forma segura todos los productos.
