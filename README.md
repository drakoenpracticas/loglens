# LogLens

Una CLI sin dependencias que convierte logs de aplicaciones en formato JSON Lines en un informe Markdown. Funciona sin conexión y no incluye los mensajes de los eventos en el informe.

## Uso

Requiere Python 3.10 o posterior. Ejecuta los comandos desde la carpeta del proyecto:

```bash
python3 loglens.py examples/application.jsonl
python3 loglens.py examples/application.jsonl -o resumen.md
python3 loglens.py examples/application.jsonl --min-level WARNING
python3 loglens.py examples/application.jsonl --min-level WARNING --timeline
python3 loglens.py examples/application.jsonl --service web --min-level WARNING --timeline
cat examples/application.jsonl | python3 loglens.py - --strict
python3 -m unittest discover -s tests -v
```

Cada línea no vacía debe ser un objeto JSON UTF-8. Los campos opcionales son `level` y `service`; con `--timeline` también se procesa `timestamp`. Se ignora el resto. Los niveles no distinguen mayúsculas y minúsculas; `WARN` se cuenta como `WARNING`, y `FATAL` como `CRITICAL`. Los niveles desconocidos o ausentes cuentan como `UNKNOWN`. Los servicios ausentes, vacíos o no textuales se agrupan como `(unspecified)`.

Con `--min-level WARNING`, solo entran en las tablas los avisos, errores y críticos. Los niveles desconocidos también quedan fuera al aplicar un filtro. El total de líneas válidas no cambia: el informe muestra cuántas se filtraron.

Con `--service web` solo se incluyen los eventos de `web`. La coincidencia es exacta y distingue mayúsculas y minúsculas después de recortar espacios. Usa `--service "(unspecified)"` para el grupo sin nombre. Se puede combinar con `--min-level` y `--timeline`: un evento que no supera ambos filtros se cuenta como excluido una sola vez. Los totales de entrada y el comportamiento de `--strict` no cambian.

El informe contiene recuentos por nivel y servicio, incluidos errores y eventos críticos. Las líneas vacías se cuentan por separado; las líneas con un JSON incompleto o que no sea un objeto se consideran inválidas. Los nombres de servicio se incluyen en el informe: si contienen datos privados, anonimízalos antes de compartir el resultado.

La opción `--timeline` agrupa los errores y críticos incluidos por hora UTC. Usa marcas ISO 8601 con zona (por ejemplo, `2026-12-04T20:45:15+01:00` o `2026-12-04T19:45:15Z`). Sin zona, con fecha inválida o sin fecha, el evento se cuenta aparte.

Códigos de salida: `0` si se genera el informe; `1` si se genera el informe con `--strict` y hay líneas inválidas; `2` ante un error de argumentos, de lectura, de codificación o de escritura. Si ya existe el archivo indicado con `-o`, se sobrescribe (excepto si es el archivo de entrada).

## Ejemplo rápido

El [informe de ejemplo](examples/summary.md) se generó con datos ficticios. El filtro conserva tres eventos: un aviso, un error y un crítico. Los dos fallos coinciden en la misma hora UTC, aunque el fichero usa zonas horarias diferentes.

Para seguir la evolución, consulta [ISSUES.md](ISSUES.md).
