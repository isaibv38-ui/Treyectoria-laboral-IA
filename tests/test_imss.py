from datetime import date
from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock
import unittest

import pymupdf

from extractor_sinavid.imss.models import ImssPage, OCRLine
from extractor_sinavid.imss.parser import parse_imss_pages, is_imss_report
from extractor_sinavid.imss.reader import ImssReader
from extractor_sinavid.imss.table import IMSS_HEADERS, imss_rows
from extractor_sinavid.infrastructure.paddle_ocr import PaddleOCRReader, _reading_order
from extractor_sinavid.presentation.trajectory_imss import add_imss
from extractor_sinavid.presentation.trajectory_isr import OUTPUT_HEADERS, rows_with_isr
from extractor_sinavid.reconciliation.models import HEADERS, EVIDENCE_HEADERS, ISSUE_HEADERS, Trajectory

HEADER = """Constancia de Semanas Cotizadas
Estimado(a),
PERSONA DE PRUEBA
Fecha de emisión del reporte
06 / 09 / 2026
NSS: 00000000000
CURP: XXXX900101HDFXXX00
Total de semanas cotizadas
353
Tu historia laboral
"""
FIRST = """Nombre del patrón
EMPRESA DE PRUEBA SA DE CV
Registro Patronal
Y1234567890
Entidad federativa
CIUDAD DE MÉXICO
Fecha de alta
01/02/2020
Fecha de baja
15/03/2022
Salario Base de Cotización
$ 500.25
"""
SECOND = """Nombre del patrón EMPRESA DEMO
Registro Patronal (602756110
Entidad federativa MÉXICO
Fecha de alta 16/04/2022 Fecha de baja Vigente Salario Base de Cotización $ 725.00
Importante
"""


def example():
    return parse_imss_pages((ImssPage(1, HEADER+FIRST+SECOND),))


class ParserTests(unittest.TestCase):
    def test_native_and_personal_summary(self):
        result = example()
        self.assertEqual(result.personal.report_date, date(2026, 9, 6))
        self.assertEqual(result.personal.total_weeks, 353)
        self.assertEqual(result.personal.nss, "00000000000")
        self.assertEqual(len(result.periods), 2)
        first, second = result.periods
        self.assertEqual(first.start, date(2020, 2, 1))
        self.assertEqual(first.end, date(2022, 3, 15))
        self.assertEqual(first.salary, Decimal("500.25"))
        self.assertEqual(first.entity, "Ciudad de México")
        self.assertEqual(second.end_display, "A LA FECHA")
        self.assertEqual(second.registration, "C602756110")
        self.assertTrue(second.warnings)

    def test_missing_or_invalid_baja_not_current(self):
        for replacement in ("", "Fecha de baja 31/02/2022\n"):
            with self.subTest(replacement=replacement):
                text = HEADER+FIRST.replace("Fecha de baja\n15/03/2022\n", replacement)
                p, = parse_imss_pages((ImssPage(1, text),)).periods
                self.assertIsNone(p.end_display)
                self.assertFalse(p.current)
                self.assertTrue(p.warnings)

    def test_grouped_headers_and_values(self):
        text = HEADER+FIRST.replace("Fecha de alta\n01/02/2020\nFecha de baja\n15/03/2022\nSalario Base de Cotización\n$ 500.25",
                                    "Fecha de alta Fecha de baja Salario Base de Cotización\n01 / 02 / 2020 15/03/2022 $ 500.25")
        p, = parse_imss_pages((ImssPage(1, text),)).periods
        self.assertEqual((p.start, p.end, p.salary), (date(2020, 2, 1), date(2022, 3, 15), Decimal("500.25")))

    def test_cross_page_and_no_entity_guess_from_employer(self):
        head, tail = FIRST.split("Fecha de alta")
        result = parse_imss_pages((ImssPage(1, HEADER+head.replace("CIUDAD DE MÉXICO", "DESCONOCIDA")),
                                   ImssPage(2, "Fecha de alta"+tail, True)))
        p, = result.periods
        self.assertEqual(p.pages, (1, 2))
        self.assertTrue(p.used_ocr)
        self.assertEqual(p.entity, "")

    def test_invalid_document(self):
        self.assertFalse(is_imss_report("Informe laboral Fecha de alta Nombre del patrón"))
        with self.assertRaises(ValueError):
            parse_imss_pages((ImssPage(1, "Otro documento"),))

    def test_raw_export_has_no_personal_fields(self):
        result = example()
        rows = imss_rows(result)
        self.assertTrue(all(len(row)==len(IMSS_HEADERS) for row in rows))
        self.assertNotIn(result.personal.nss, str(rows))
        self.assertNotIn(result.personal.curp, str(rows))


class PdfTests(unittest.TestCase):
    def test_digital_and_mixed_page_ocr_fallback(self):
        with TemporaryDirectory() as folder:
            path = Path(folder)/"constancia.pdf"
            with pymupdf.open() as doc:
                p = doc.new_page()
                p.insert_text((40, 40), HEADER+FIRST, fontsize=9)
                # Página de imagen sin capa de texto, con salida OCR simulada.
                p = doc.new_page()
                p.draw_rect(p.rect, color=(0, 0, 0), width=1)
                doc.save(path)
            ocr = Mock()
            ocr.read.return_value = ImssPage(2, SECOND, True, (OCRLine("Vigente", (0,0,10,10), .60),))
            result = ImssReader(ocr).read(path)
            self.assertEqual(ocr.read.call_count, 1)
            self.assertEqual(len(result.periods), 2)
            self.assertTrue(result.pages[1].used_ocr)
            self.assertTrue(result.warnings)

    def test_digital_without_paddle(self):
        with TemporaryDirectory() as folder:
            path = Path(folder)/"digital.pdf"
            with pymupdf.open() as doc:
                doc.new_page().insert_text((40, 40), HEADER+FIRST+SECOND, fontsize=9)
                doc.save(path)
            ocr = Mock()
            self.assertEqual(len(ImssReader(ocr).read(path).periods), 2)
            ocr.read.assert_not_called()

    def test_required_ocr_error_is_not_silently_ignored(self):
        with TemporaryDirectory() as folder:
            path = Path(folder)/"scanned.pdf"
            with pymupdf.open() as doc:
                page = doc.new_page()
                page.draw_rect(page.rect, color=(0,0,0))
                doc.save(path)
            ocr = Mock()
            ocr.read.side_effect = RuntimeError("missing")
            with self.assertRaisesRegex(ValueError, "PaddleOCR"):
                ImssReader(ocr).read(path)

    def test_paddle_adapter_lazy_and_coordinates(self):
        factory = Mock()
        pipeline = factory.return_value
        result = Mock()
        result.json = {"res": {"rec_texts": ["baja", "Fecha"],
                              "rec_boxes": [[100,10,150,30], [20,11,90,31]],
                              "rec_scores": [.9, .99]}}
        pipeline.predict.return_value = [result]
        ocr = PaddleOCRReader(dpi=72, factory=factory)
        factory.assert_not_called()
        with pymupdf.open() as doc:
            p = doc.new_page()
            recognized = ocr.read(p)
            ocr.read(p)
        factory.assert_called_once()
        self.assertEqual(factory.call_args.kwargs["lang"], "es")
        self.assertEqual(recognized.text, "Fecha\nbaja")
        self.assertEqual(len(recognized.lines), 2)


class IntegrationTests(unittest.TestCase):
    def test_preserves_existing_rows_and_calculates_only_rusp(self):
        d = {"ID": "T0001", "Emp-Inst": "INSTITUCIÓN FICTICIA",
             "F-Ini": date(2021,1,1), "F-Fin": date(2026,12,15),
             "Sueldo": Decimal("30000"), "Concepto sueldo": "RUSP: sueldo base + compensación",
             "Fuente(s)": "SINAVID / RUSP"}
        original = tuple(d.get(h, "") for h in HEADERS)
        base = Trajectory((original,), (), (), (), date(2026,12,31))
        combined = add_imss(base, example())
        self.assertEqual(len(combined.rows), 3)
        self.assertEqual(combined.rows[1], original)
        self.assertEqual(base.rows, (original,))
        self.assertEqual(combined.events, base.events)
        self.assertTrue(all(len(r)==len(EVIDENCE_HEADERS) for r in combined.evidence))
        self.assertTrue(all(len(r)==len(ISSUE_HEADERS) for r in combined.issues))
        display = [dict(zip(OUTPUT_HEADERS,r)) for r in rows_with_isr(combined)]
        self.assertEqual(display[1]["Sueldo neto"], Decimal("25480.35"))
        for row in (display[0], display[2]):
            self.assertEqual(row["Fuente(s)"], "IMSS")
            self.assertEqual(row["Sector"], "")
            self.assertEqual(row["Puesto"], "")
            self.assertIsNone(row["Sueldo neto"])

    def test_imss_only_no_dedup_and_noop(self):
        base = Trajectory((), (), (), (), date(2026,12,31))
        result = example()
        self.assertIs(add_imss(base, None), base)
        self.assertEqual(len(add_imss(base, result).rows), 2)


if __name__ == "__main__":
    unittest.main()
