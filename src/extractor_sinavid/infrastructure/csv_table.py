"""Exportación local, UTF-8 con BOM, sin reemplazar archivos existentes."""
import csv
from datetime import date
from pathlib import Path
import re


def cell(value):
    if value is None:
        return ""
    if isinstance(value, date):
        return value.isoformat()
    if not isinstance(value, str):
        return str(value)
    # Evitar ejecución de fórmulas al abrir archivos de origen no confiable en Excel.
    if value.lstrip().startswith(("=", "+", "-", "@")) and not re.fullmatch(r"[+-]?\d+(?:\.\d+)?", value):
        return "'" + value
    return value


def export_csv(path: Path, headers, rows):
    path = Path(path)
    headers = tuple(headers)
    rows = tuple(tuple(cell(v) for v in row) for row in rows)
    if any(len(row) != len(headers) for row in rows):
        raise ValueError("La tabla contiene filas incompatibles con sus encabezados.")
    created = False
    try:
        with path.open("x", encoding="utf-8-sig", newline="") as stream:
            created = True
            writer = csv.writer(stream)
            writer.writerow(headers)
            writer.writerows(rows)
    except BaseException:
        if created:
            path.unlink(missing_ok=True)
        raise
