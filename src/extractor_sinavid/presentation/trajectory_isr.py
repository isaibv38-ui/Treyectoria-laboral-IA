"""Agrega el sueldo neto RUSP a la presentación sin alterar la trayectoria."""
from datetime import date
from decimal import Decimal, DecimalException

from ..calculadora_isr import calcular_isr
from ..reconciliation.models import HEADERS, EVIDENCE_HEADERS, Trajectory

_SALARY = HEADERS.index("Sueldo")
_CONCEPT = HEADERS.index("Concepto sueldo")
_END = HEADERS.index("F-Fin")
_INSERT = _SALARY + 1
OUTPUT_HEADERS = HEADERS[:_INSERT] + ("Sueldo neto",) + HEADERS[_INSERT:]


def _net_salary(row: tuple, documented_end: date | None = None) -> Decimal | None:
    if row[_CONCEPT] != "RUSP: sueldo base + compensación":
        return None
    salary, end = row[_SALARY], row[_END]
    if end == "A LA FECHA":
        end = documented_end
    if salary is None or not isinstance(end, date):
        return None
    try:
        return calcular_isr(ingreso=salary, fecha=end,
                           periodo="MENSUAL")["neto_solo_isr"]
    except (ValueError, DecimalException):
        # Sin importe válido o tarifa histórica, no inventar un neto.
        return None


def rows_with_isr(trajectory: Trajectory) -> tuple[tuple, ...]:
    """Inserta una sola columna; preserva cada valor original y su orden."""
    # Solo evidencia de la fila salarial RUSP efectivamente elegida.
    e = {name: i for i, name in enumerate(EVIDENCE_HEADERS)}
    dates: dict[str, set[date]] = {}
    for item in trajectory.evidence:
        if item[e["fuente"]] == "RUSP" and item[e["fila_salarial_elegida"]] == "Sí":
            end = item[e["termino_ajustado"]]
            if isinstance(end, date):
                dates.setdefault(item[e["id_trayectoria"]], set()).add(end)
    def net(row):
        values = dates.get(row[HEADERS.index("ID")], set())
        documented_end = next(iter(values)) if len(values) == 1 else None
        return _net_salary(row, documented_end)
    return tuple(row[:_INSERT] + (net(row),) + row[_INSERT:]
                 for row in trajectory.rows)
