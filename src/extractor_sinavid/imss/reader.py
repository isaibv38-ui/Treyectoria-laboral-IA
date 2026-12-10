"""Lectura IMSS por página; no modifica PdfReader ni Tesseract de SINAVID."""
from pathlib import Path
import os
import re
import traceback

import pymupdf

from ..infrastructure.paddle_ocr import PaddleOCRReader
from ..infrastructure.rapid_ocr import RapidOCRReader
from .models import ImssPage, ImssResult
from .parser import parse_imss_pages


def _large_image(page) -> bool:
    area = page.rect.get_area()
    if area <= 0:
        return False
    # No confundir los pequeños logotipos de un PDF digital con una página escaneada.
    return any((pymupdf.Rect(info["bbox"]) & page.rect).get_area() >= area * .35
               for info in page.get_image_info())


class ImssReader:
    def __init__(self, ocr=None, min_chars: int = 80, force_ocr: bool = False):
        self.ocr = ocr if ocr is not None else PaddleOCRReader()
        self.min_chars = min_chars
        self.force_ocr = force_ocr

    def read(self, path: Path) -> ImssResult:
        path = Path(path)
        if not path.is_file() or path.suffix.lower() != ".pdf":
            raise ValueError("Seleccione una constancia IMSS en PDF.")
        pages, warnings = [], []
        with pymupdf.open(path) as doc:
            if doc.needs_pass:
                raise ValueError("El PDF IMSS requiere una contraseña.")
            for page in doc:
                text = page.get_text(sort=True)
                native = ImssPage(page.number+1, text)
                sparse = sum(c.isalnum() for c in text) < self.min_chars
                has_history_data = bool(re.search(r"Nombre\s+del\s+patr[oó]n|Fecha\s+de\s+(?:alta|baja)|Registro\s+Patronal", text, re.I))
                raster = _large_image(page)
                if not self.force_ocr and not sparse and (not raster or has_history_data):
                    pages.append(native)
                    continue
                if (not self.force_ocr and not text.strip() and not page.get_image_info()
                        and not page.get_drawings()):
                    pages.append(native)  # Página vacía, no necesita OCR.
                    continue
                try:
                    recognized = self.ocr.read(page)
                except Exception as exc:
                    # Diagnóstico local en terminal; no guardar ni transmitir datos del expediente.
                    traceback.print_exc()
                    # No publicar un resultado que omita silenciosamente páginas escaneadas.
                    raise ValueError(f"IMSS: no fue posible procesar la página {native.number} con {type(self.ocr).__name__} (RapidOCR/PaddleOCR). {type(exc).__name__}: "
                                     "Consulte la causa detallada en la terminal de PowerShell. "
                                     "Compruebe instalación del extra IMSS y modelos OCR.") from exc
                if not recognized.text.strip():
                    warnings.append(f"Página {native.number}: OCR no encontró texto; revisar la constancia.")
                    pages.append(native)
                else:
                    if any(line.confidence < .75 for line in recognized.lines):
                        warnings.append(f"Página {native.number}: texto OCR de baja confianza; verificar datos.")
                    pages.append(recognized)
        return parse_imss_pages(tuple(pages), tuple(warnings))


def load_imss(path: Path) -> ImssResult:
    backend = os.getenv("TRAYECTORIA_IMSS_OCR", "rapid").lower()
    if backend not in ("rapid", "paddle"):
        raise ValueError("TRAYECTORIA_IMSS_OCR debe ser rapid o paddle.")
    ocr = RapidOCRReader() if backend == "rapid" else PaddleOCRReader()
    return ImssReader(ocr=ocr).read(path)
