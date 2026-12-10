"""Lectura de quincenas originales; no utiliza la agrupación RUSP heredada."""
from __future__ import annotations

import csv
from calendar import monthrange
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path
import re

from .formatting import normalized
from .rusp import RUSP_COLUMNS, column_indexes

FIELDS = (
    "anio", "mes", "quincena", "id_ramo", "id_ur", "institucion",
    "id_ur_reportada", "ur_reportada", "nombre_puesto", "nivel_tab_pagado",
    "codigo_presupuestal", "tipo_plaza", "tipo_personal", "tipo_contratacion",
    "id_tipo_puesto_estrategico", "tipo_funcion", "fecha_ingreso_apf",
    "fecha_ingreso_institucion", "fecha_alta_ultimo_puesto",
    "sueldo_base_tab", "compensacion_garantizada",
)
RAW_HEADERS = ("fila_origen",) + FIELDS
ALIASES = dict(zip(
    ("anio", "mes", "quincena", "institucion", "nombre_puesto", "ur_reportada",
     "sueldo_base_tab", "compensacion_garantizada"),
    ("year", "month", "fortnight", "institution", "position", "unit", "salary", "compensation"),
))
REQUIRED = ("year", "month", "fortnight", "institution", "position")


def text(value: object) -> str:
    if value is None:
        return ""
    if isinstance(value, datetime):
        return value.date().strftime("%d/%m/%Y")
    if isinstance(value, date):
        return value.strftime("%d/%m/%Y")
    return str(value).strip()


def code(value: object) -> str:
    value = text(value)
    return value[:-2] if re.fullmatch(r"\d+\.0", value) else value


def declared(value: object) -> date | None:
    value = text(value)
    for pattern in ("%d/%m/%Y", "%Y-%m-%d", "%Y-%m-%d %H:%M:%S"):
        try:
            return datetime.strptime(value, pattern).date()
        except ValueError:
            pass
    return None


def integer(value: object) -> int:
    n = Decimal(text(value))
    if not n.is_finite() or n != n.to_integral_value():
        raise ValueError("No es un entero")
    return int(n)


def money(value: object) -> Decimal | None:
    """Distingue ausencia, cero y valor inválido; acepta formatos monetarios comunes."""
    raw = text(value)
    if not raw:
        return None
    raw = re.sub(r"^(?:MXN\s*|\$\s*)", "", raw, flags=re.IGNORECASE).strip()
    if re.fullmatch(r"\d{1,3}(,\d{3})+(\.\d+)?", raw):
        raw = raw.replace(",", "")
    elif re.fullmatch(r"\d{1,3}(\.\d{3})+,\d{1,2}", raw):
        raw = raw.replace(".", "").replace(",", ".")
    elif re.fullmatch(r"\d+,\d{1,2}", raw):
        raw = raw.replace(",", ".")
    if not re.fullmatch(r"\d+(?:\.\d+)?", raw):
        return None
    try:
        n = Decimal(raw)
        return n.quantize(Decimal("0.01")) if n.is_finite() else None
    except InvalidOperation:
        return None


def fortnight_dates(year: int, month: int, q: int) -> tuple[date, date]:
    """Fecha base de RUSP: exactamente las cuatro reglas acordadas."""
    if not 1900 <= year <= 9999 or not 1 <= month <= 12 or q not in (1, 2):
        raise ValueError("Año, mes o quincena inválidos")
    if q == 2:
        return date(year, month, 1), date(year, month, 15)
    previous_year, previous_month = (year - 1, 12) if month == 1 else (year, month - 1)
    return (date(previous_year, previous_month, 16),
            date(previous_year, previous_month, monthrange(previous_year, previous_month)[1]))


@dataclass(frozen=True)
class Report:
    number: int
    year: int
    month: int
    q: int
    values: tuple[str, ...]
    basic: Decimal | None
    compensation: Decimal | None

    def get(self, name: str) -> str:
        return self.values[FIELDS.index(name)]

    @property
    def ref(self) -> str:
        return f"R{self.number}"

    @property
    def serial(self) -> int:
        return self.year * 24 + (self.month - 1) * 2 + self.q - 1

    @property
    def nominal(self) -> tuple[date, date]:
        return (date(self.year, self.month, 1 if self.q == 1 else 16),
                date(self.year, self.month, 15 if self.q == 1 else monthrange(self.year, self.month)[1]))

    @property
    def start(self) -> date:
        return fortnight_dates(self.year, self.month, self.q)[0]

    @property
    def end(self) -> date:
        return fortnight_dates(self.year, self.month, self.q)[1]

    @property
    def salary(self) -> Decimal | None:
        if self.basic is None or self.compensation is None:
            return None
        return self.basic + self.compensation

    @property
    def institution(self) -> str:
        return self.get("institucion")

    @property
    def unit(self) -> str:
        return self.get("ur_reportada")

    @property
    def ramo(self) -> str:
        return self.get("id_ramo")

    @property
    def ur_code(self) -> str:
        return self.get("id_ur")

    @property
    def reported_ur_code(self) -> str:
        return self.get("id_ur_reportada")

    @property
    def alta(self) -> date | None:
        return declared(self.get("fecha_alta_ultimo_puesto"))


@dataclass(frozen=True)
class RuspData:
    reports: tuple[Report, ...]
    raw_rows: tuple[tuple, ...]
    warnings: tuple[tuple[str, str], ...]


def parse_rows(rows) -> RuspData:
    """Conserva la fila fuente, incluso si no puede generar una quincena válida."""
    rows = tuple(tuple(row) for row in rows)
    if not rows:
        raise ValueError("Archivo RUSP vacío.")
    candidates = [column_indexes(row) for row in rows[:50]]
    h = max(range(len(candidates)), key=lambda i: sum(candidates[i][k] is not None for k in REQUIRED))
    aliases = candidates[h]
    missing = [RUSP_COLUMNS[k][0] for k in REQUIRED if aliases[k] is None]
    if missing:
        raise ValueError("Faltan columnas RUSP: " + ", ".join(missing))
    names = [normalized(v).replace(" ", "_") for v in rows[h]]
    populated = [n for n in names if n]
    if len(populated) != len(set(populated)):
        raise ValueError("Encabezados RUSP duplicados.")
    indexes = {
        k: names.index(k) if k in names else aliases.get(ALIASES.get(k, ""))
        for k in FIELDS
    }
    raw, reports, warnings = [], [], []
    for field in ("sueldo_base_tab", "compensacion_garantizada"):
        if indexes[field] is None:
            warnings.append(("RUSP", f"No existe la columna {field}; no se sustituirá por cero."))
    for number, row in enumerate(rows[h + 1:], h + 2):
        if not any(text(v) for v in row):
            continue
        def at(k):
            i = indexes[k]
            return row[i] if i is not None and i < len(row) else None
        vals = tuple(code(at(k)) if k in ("id_ramo", "id_ur", "id_ur_reportada",
                     "nivel_tab_pagado", "codigo_presupuestal") else text(at(k)) for k in FIELDS)
        # Preserve leading zero when the original spreadsheet stores a ramo as a number.
        ramo = vals[FIELDS.index("id_ramo")]
        if ramo.isdigit():
            vals = tuple(ramo.zfill(2) if k == "id_ramo" else v for k, v in zip(FIELDS, vals))
        raw.append((number, *vals))
        ref = f"R{number}"
        try:
            y, m, q = (integer(at(k)) for k in ("anio", "mes", "quincena"))
            fortnight_dates(y, m, q)
        except (InvalidOperation, ValueError, OverflowError):
            warnings.append((ref, "Año, mes o quincena inválidos; fila conservada en la vista original."))
            continue
        basic, comp = money(at("sueldo_base_tab")), money(at("compensacion_garantizada"))
        if basic is None or comp is None:
            warnings.append((ref, "Remuneración incompleta o inválida."))
        report = Report(number, y, m, q, vals, basic, comp)
        for field in ("fecha_ingreso_apf", "fecha_ingreso_institucion", "fecha_alta_ultimo_puesto"):
            if report.get(field) and declared(report.get(field)) is None:
                warnings.append((ref, f"Fecha declarada inválida: {field}."))
        if not report.institution or not report.get("nombre_puesto"):
            warnings.append((ref, "Institución o puesto ausente; no se completará automáticamente."))
        reports.append(report)
    return RuspData(tuple(sorted(reports, key=lambda r: (r.serial, r.number))), tuple(raw), tuple(warnings))


def load_records(path: Path) -> RuspData:
    path = Path(path)
    if path.suffix.lower() == ".csv":
        with path.open(encoding="utf-8-sig", newline="") as stream:
            sample = stream.read(16384)
            stream.seek(0)
            try:
                dialect = csv.Sniffer().sniff(sample, delimiters=",;\t")
            except csv.Error:
                dialect = csv.excel
            return parse_rows(csv.reader(stream, dialect))
    if path.suffix.lower() in (".xlsx", ".xls"):
        import pandas as pd
        frame = pd.read_excel(path, dtype=object, keep_default_na=False, sheet_name=0, header=None)
        return parse_rows(frame.itertuples(index=False, name=None))
    raise ValueError("Seleccione un archivo RUSP CSV, XLSX o XLS.")
