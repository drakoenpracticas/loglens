# Primeros issues

## 1. Añadir un filtro por nivel mínimo
- Rama: `feat/min-level`.
- Criterio: `--min-level WARNING` excluye los eventos de niveles inferiores de las tablas; el resumen indica cuántos eventos se excluyeron.
- Pruebas: orden de niveles, alias y comportamiento de `UNKNOWN`. Sin opción, la salida actual se mantiene.

## 2. Agrupar errores por hora UTC
- Rama: `feat/error-timeline`.
- Criterio: una tabla opcional agrupa `ERROR` y `CRITICAL` por hora tras normalizar marcas ISO 8601 con zona horaria. Los errores sin fecha válida quedan en un grupo aparte.
- Pruebas: distintas zonas horarias, medianoche y fechas no válidas.

## 3. Preparar GitHub Actions y cerrar la versión 0.1
- Rama: `chore/test-matrix`.
- Criterio: las pruebas pasan en las versiones mínimas y actuales de Python; README, muestra e informe de ejemplo actualizados. Crear la etiqueta de versión después de integrar y verificar los cambios.
