"""Tabla de extracción IMSS; excluye identificadores personales."""
from .models import ImssResult

IMSS_HEADERS = ("Patrón", "Registro patronal", "Entidad federativa", "Fecha de alta",
                "Fecha de baja", "SBC IMSS", "Página(s)", "Extracción", "Advertencias")


def imss_rows(result: ImssResult) -> tuple[tuple, ...]:
    return tuple((p.employer, p.registration, p.entity, p.start, p.end_display,
                  p.salary, ", ".join(map(str, p.pages)),
                  "PaddleOCR" if p.used_ocr else "Texto PDF", " ".join(p.warnings))
                 for p in result.periods)
