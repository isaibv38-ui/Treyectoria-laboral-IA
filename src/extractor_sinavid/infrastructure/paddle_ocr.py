"""Adaptador PaddleOCR 3.x: inferencia local, inicialización diferida y coordenadas."""
from __future__ import annotations

import os
from typing import Callable

from ..imss.models import ImssPage, OCRLine


def _reading_order(lines: list[OCRLine]) -> tuple[OCRLine, ...]:
    """Agrupar cajas de altura semejante en renglones antes de ordenar por X."""
    rows: list[list[OCRLine]] = []
    for line in sorted(lines, key=lambda item: ((item.bbox[1]+item.bbox[3])/2, item.bbox[0])):
        y = (line.bbox[1]+line.bbox[3])/2
        if rows:
            previous = rows[-1][0]
            center = (previous.bbox[1]+previous.bbox[3])/2
            tolerance = max(2.0, min(line.bbox[3]-line.bbox[1],
                                     previous.bbox[3]-previous.bbox[1])*0.55)
            if abs(y-center) <= tolerance:
                rows[-1].append(line)
                continue
        rows.append([line])
    return tuple(item for row in rows for item in sorted(row, key=lambda item: item.bbox[0]))


def text_from_lines(lines: tuple[OCRLine, ...]) -> str:
    # Cada caja es un fragmento de texto; los saltos también permiten etiquetas partidas.
    return "\n".join(line.text for line in lines)


class PaddleOCRReader:
    def __init__(self, dpi: int = 300, factory: Callable | None = None):
        self.dpi = dpi
        self._factory = factory
        self._pipeline = None

    def _get_pipeline(self):
        if self._pipeline is None:
            try:
                if self._factory is None:
                    from paddleocr import PaddleOCR
                    factory = PaddleOCR
                else:
                    factory = self._factory
                options = dict(lang="es", ocr_version="PP-OCRv5", device="cpu",
                               use_doc_orientation_classify=False,
                               use_doc_unwarping=False, use_textline_orientation=True,
                               enable_mkldnn=False, cpu_threads=4,
                               text_det_limit_side_len=1920, text_det_limit_type="max")
                # Se pueden aprovisionar los modelos por adelantado en equipos sin red.
                for env, key in (("IMSS_OCR_DET_MODEL_DIR", "text_detection_model_dir"),
                                 ("IMSS_OCR_REC_MODEL_DIR", "text_recognition_model_dir"),
                                 ("IMSS_OCR_ORI_MODEL_DIR", "textline_orientation_model_dir")):
                    if os.getenv(env):
                        options[key] = os.environ[env]
                self._pipeline = factory(**options)
            except Exception as exc:
                raise RuntimeError("No se pudo iniciar PaddleOCR. Instale el extra IMSS "
                                   "(pip install -e '.[imss]') y compruebe los modelos "
                                   f"locales y PaddlePaddle ({type(exc).__name__}).") from exc
        return self._pipeline

    def read(self, page) -> ImssPage:
        import pymupdf
        try:
            import numpy as np
        except ImportError as exc:
            raise RuntimeError("Instale las dependencias opcionales IMSS (.[imss]).") from exc
        pix = page.get_pixmap(dpi=self.dpi, colorspace=pymupdf.csRGB, alpha=False)
        # PaddleOCR interpreta matrices de OpenCV en BGR.
        image = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width, 3)
        image = np.ascontiguousarray(image[:, :, ::-1])
        pipeline = self._get_pipeline()
        lines = []
        for result in pipeline.predict(image):
            # API documentada: JSON del resultado contiene el objeto res.
            data = result.json
            if callable(data):
                data = data()
            data = data.get("res", data)
            texts, boxes, scores = data["rec_texts"], data["rec_boxes"], data["rec_scores"]
            if not (len(texts) == len(boxes) == len(scores)):
                raise ValueError("PaddleOCR devolvió textos y coordenadas incompatibles.")
            for text, box, score in zip(texts, boxes, scores):
                if not str(text).strip():
                    continue
                x0, y0, x1, y1 = map(float, box)
                # Coordenadas en puntos de la página renderizada (orientación visible).
                sx, sy = page.rect.width/pix.width, page.rect.height/pix.height
                lines.append(OCRLine(str(text).strip(), (x0*sx, y0*sy, x1*sx, y1*sy), float(score)))
        ordered = _reading_order(lines)
        return ImssPage(page.number+1, text_from_lines(ordered), True, ordered)
