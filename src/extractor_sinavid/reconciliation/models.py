"""Esquemas de salida estables y auditables."""
from dataclasses import dataclass
from datetime import date

from ..domain.models import Period
from ..rusp.records import Report

HEADERS = ("ID", "Sector", "Emp-Inst", "Puesto", "F-Ini", "F-Fin", "Sueldo",
           "Concepto sueldo", "Fuente(s)", "Observaciones", "UR reportada",
           "Nivel tabular", "Fecha ingreso APF", "Fecha ingreso institución",
           "Fecha alta último puesto", "Tipo de plaza", "Tipo de contratación",
           "Confiabilidad", "ID evidencia")
EVENT_HEADERS = ("fecha", "evento", "referencias", "detalle")
ISSUE_HEADERS = ("tipo", "inicio", "termino", "referencias", "detalle")
EVIDENCE_HEADERS = ("id_trayectoria", "referencia", "fuente", "origen",
                    "inicio_nominal", "termino_nominal", "inicio_ajustado",
                    "termino_ajustado", "inicio_propuesto", "termino_propuesto",
                    "institucion", "pagaduria_o_ur", "puesto", "nivel",
                    "sueldo_base", "compensacion", "fecha_alta",
                    "fila_salarial_elegida", "detalle")


@dataclass(frozen=True)
class Contribution:
    ref: str
    period: Period
    end: date


@dataclass
class Episode:
    members: list[Contribution]

    @property
    def start(self) -> date:
        return self.members[0].period.start_date

    @property
    def end(self) -> date:
        return self.members[-1].end

    @property
    def institution(self) -> str:
        return self.members[0].period.institution

    @property
    def unit(self) -> str:
        return self.members[0].period.payroll_unit or ""

    @property
    def open(self) -> bool:
        return self.members[-1].period.end_date is None


@dataclass(frozen=True)
class Block:
    reports: tuple[Report, ...]

    @property
    def first(self) -> Report:
        return self.reports[0]

    @property
    def last(self) -> Report:
        return self.reports[-1]

    @property
    def start(self) -> date:
        return self.first.start

    @property
    def end(self) -> date:
        return self.last.end


@dataclass(frozen=True)
class Trajectory:
    rows: tuple[tuple, ...]
    events: tuple[tuple, ...]
    issues: tuple[tuple, ...]
    evidence: tuple[tuple, ...]
    cutoff: date
