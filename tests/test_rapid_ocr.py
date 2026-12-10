import unittest
from types import SimpleNamespace
import pymupdf
import numpy as np
from extractor_sinavid.infrastructure.rapid_ocr import RapidOCRReader

class RapidOCRTests(unittest.TestCase):
    def test_fake_engine_coordinates_and_order(self):
        result = SimpleNamespace(txts=("B","A"),
            boxes=np.array([[[50,5],[70,5],[70,15],[50,15]],
                            [[10,5],[30,5],[30,15],[10,15]]]),
            scores=(.70,.98))
        with pymupdf.open() as doc:
            page = doc.new_page(width=100,height=100)
            reader = RapidOCRReader(dpi=72,factory=lambda: lambda image: result)
            output = reader.read(page)
            self.assertEqual(output.text, "A\nB")
            self.assertEqual(output.lines[0].bbox, (10.,5.,30.,15.))
            self.assertEqual(output.lines[1].confidence, .70)

    def test_real_configuration_without_downloading_models(self):
        # RapidOCR >=3.10 inicializa los modelos de forma diferida.
        # Esta prueba verifica el contrato real de parámetros, sin inferencia ni red.
        try:
            from rapidocr import EngineType, OCRVersion, ModelType
        except ImportError:
            self.skipTest("Instale el extra imss para probar la configuración real")
        engine = RapidOCRReader()._get_engine()
        self.assertEqual(engine.cfg.Det.engine_type, EngineType.ONNXRUNTIME)
        self.assertEqual(engine.cfg.Det.ocr_version, OCRVersion.PPOCRV6)
        self.assertEqual(engine.cfg.Rec.model_type, ModelType.SMALL)
        self.assertEqual(engine.cfg.Rec.lang_type, "es")
        self.assertEqual(engine.cfg.Cls.ocr_version, OCRVersion.PPOCRV4)
