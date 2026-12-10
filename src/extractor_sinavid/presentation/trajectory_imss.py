"""Integrar IMSS al resultado sin modificar reglas, filas ni IDs SINAVID–RUSP."""
from dataclasses import replace
from datetime import date

from ..imss.models import ImssResult
from ..reconciliation.models import HEADERS, EVIDENCE_HEADERS, Trajectory


def _row(headers, values):
    return tuple(values.get(header, "") for header in headers)


def add_imss(trajectory: Trajectory, imss: ImssResult | None) -> Trajectory:
    if imss is None:
        return trajectory
    rows, issues, evidence = list(trajectory.rows), list(trajectory.issues), list(trajectory.evidence)
    issues.append(("IDENTIDAD_IMSS_NO_VERIFICADA", None, None, "IMSS",
                   "Cargue constancias de la misma persona; no se verifica identidad entre fuentes."))
    for warning in imss.warnings:
        issues.append(("ADVERTENCIA_IMSS", None, None, "IMSS", warning))
    for i, period in enumerate(imss.periods, 1):
        ident, ref = f"I{i:04d}", f"I{i}"
        origin = "Página(s) " + ", ".join(map(str, period.pages))
        notes = []
        if period.registration:
            notes.append("Registro patronal: " + period.registration)
        if period.entity:
            notes.append("Entidad: " + period.entity)
        notes.append("Puesto y sector no reportados. SBC IMSS: no equivale a sueldo mensual.")
        if period.used_ocr:
            notes.append("Extracción PaddleOCR; verificar documento.")
        notes.extend(period.warnings)
        detail = " ".join(notes)
        rows.append(_row(HEADERS, {
            "ID": ident, "Emp-Inst": period.employer, "F-Ini": period.start,
            "F-Fin": period.end_display, "Sueldo": period.salary,
            "Concepto sueldo": "IMSS: Salario Base de Cotización", "Fuente(s)": "IMSS",
            "Observaciones": detail, "Confiabilidad": "E" if period.warnings or period.used_ocr else "C",
            "ID evidencia": ref,
        }))
        evidence.append(_row(EVIDENCE_HEADERS, {
            "id_trayectoria": ident, "referencia": ref, "fuente": "IMSS", "origen": origin,
            "inicio_nominal": period.start, "termino_nominal": period.end_display,
            "inicio_ajustado": period.start, "termino_ajustado": period.end_display,
            "inicio_propuesto": period.start, "termino_propuesto": period.end_display,
            "institucion": period.employer, "sueldo_base": period.salary,
            "detalle": detail,
        }))
        for warning in period.warnings:
            issues.append(("CAMPO_IMSS_INCOMPLETO", period.start, period.end, ref, warning))
    # El motor original ordena de la fecha más antigua a la más reciente.
    # Orden estable: se conservan registros simultáneos e IDs originales.
    index = HEADERS.index("F-Ini")
    rows.sort(key=lambda row: (not isinstance(row[index], date),
                               row[index] if isinstance(row[index], date) else date.max))
    return replace(trajectory, rows=tuple(rows), issues=tuple(issues), evidence=tuple(evidence))
