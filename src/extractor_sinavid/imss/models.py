"""Modelo IMSS independiente de las cotizaciones SINAVID y estados RUSP."""
from dataclasses import dataclass
from datetime import date
from decimal import Decimal


@dataclass(frozen=True)
class OCRLine:
    text: str
    bbox: tuple[float, float, float, float]
    confidence: float


@dataclass(frozen=True)
class ImssPage:
    number: int
    text: str
    used_ocr: bool = False
    lines: tuple[OCRLine, ...] = ()


@dataclass(frozen=True)
class PersonalSummary:
    name: str = ""
    nss: str = ""
    curp: str = ""
    report_date: date | None = None
    total_weeks: int | None = None


@dataclass(frozen=True)
class ImssPeriod:
    employer: str
    registration: str
    entity: str
    start: date | None
    end: date | None
    salary: Decimal | None
    current: bool
    pages: tuple[int, ...]
    used_ocr: bool = False
    warnings: tuple[str, ...] = ()

    @property
    def end_display(self) -> date | str | None:
        return "A LA FECHA" if self.current else self.end


@dataclass(frozen=True)
class ImssResult:
    personal: PersonalSummary
    periods: tuple[ImssPeriod, ...]
    pages: tuple[ImssPage, ...] = ()
    warnings: tuple[str, ...] = ()
