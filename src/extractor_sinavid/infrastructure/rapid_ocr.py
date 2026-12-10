"""PP-OCRv6 Small en ONNX Runtime; conserva el contrato de lectura IMSS."""
from __future__ import annotations
import os
from typing import Callable
from ..imss.models import ImssPage, OCRLine
from .paddle_ocr import _reading_order, text_from_lines

class RapidOCRReader:
    def __init__(self, dpi: int = 240, factory: Callable | None = None):
        self.dpi = dpi
        self.factory = factory
        self._engine = None

    def _get_engine(self):
        if self._engine is None:
            if self.factory is not None:
                self._engine = self.factory()
            else:
                from rapidocr import EngineType, LangCls, ModelType, OCRVersion, RapidOCR
                params = {
                    "Det.engine_type": EngineType.ONNXRUNTIME,
                    "Det.lang_type": "es",
                    "Det.ocr_version": OCRVersion.PPOCRV6,
                    "Det.model_type": ModelType.SMALL,
                    "Det.limit_side_len": 2400,
                    "Det.limit_type": "max",
                    "Rec.engine_type": EngineType.ONNXRUNTIME,
                    "Rec.lang_type": "es",
                    "Rec.ocr_version": OCRVersion.PPOCRV6,
                    "Rec.model_type": ModelType.SMALL,
                    "Cls.engine_type": EngineType.ONNXRUNTIME,
                    "Cls.lang_type": LangCls.CH,
                    "Cls.ocr_version": OCRVersion.PPOCRV4,
                    "Cls.model_type": ModelType.MOBILE,
                    "Global.max_side_len": 2400,
                    "Global.text_score": .35,
                    "EngineConfig.onnxruntime.intra_op_num_threads": 2,
                    "EngineConfig.onnxruntime.inter_op_num_threads": 1,
                }
                if model_root := os.getenv("TRAYECTORIA_OCR_MODELS"):
                    params["Global.model_root_dir"] = model_root
                self._engine = RapidOCR(params=params)
        return self._engine

    def read(self, page) -> ImssPage:
        import numpy as np
        import pymupdf
        pix = page.get_pixmap(dpi=self.dpi, colorspace=pymupdf.csRGB, alpha=False)
        rgb = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width, 3)
        result = self._get_engine()(np.ascontiguousarray(rgb[:, :, ::-1]))
        texts = result.txts if result.txts is not None else ()
        boxes = result.boxes if result.boxes is not None else ()
        scores = result.scores if result.scores is not None else ()
        if not len(texts) == len(boxes) == len(scores):
            raise ValueError("OCR devolvió texto, cajas y puntajes incompatibles.")
        sx, sy = page.rect.width / pix.width, page.rect.height / pix.height
        lines = []
        for text, box, score in zip(texts, boxes, scores):
            if not str(text).strip():
                continue
            points = np.asarray(box, dtype=float).reshape(-1, 2)
            x0, y0 = points.min(axis=0)
            x1, y1 = points.max(axis=0)
            lines.append(OCRLine(str(text).strip(),
                         (float(x0*sx), float(y0*sy), float(x1*sx), float(y1*sy)),
                         float(score)))
        ordered = _reading_order(lines)
        return ImssPage(page.number + 1, text_from_lines(ordered), True, ordered)
