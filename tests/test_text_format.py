from datetime import date
from decimal import Decimal
import unittest

from extractor_sinavid.presentation.text_format import format_rows


class TextFormat(unittest.TestCase):
    def test_institution_and_connectors(self):
        self.assertEqual(format_rows(("Emp-Inst",), [("SECRETARIA DE LA FUNCION PUBLICA",)]),
                         (("Secretaría de la Función Pública",),))

    def test_known_misspellings_and_accents(self):
        self.assertEqual(format_rows(("Puesto",), [("JEFE(A) DE DEPARTAMETO DE ADMINSTRACION",)]),
                         (("Jefe(a) de Departamento de Administración",),))

    def test_acronyms_codes_and_punctuation(self):
        self.assertEqual(format_rows(("UR reportada",), [("IMSS-BIENESTAR / OIC (ABC) UR-100 S.A. DE C.V.",)]),
                         (("IMSS-Bienestar / OIC (ABC) UR-100 S.A. de C.V.",),))

    def test_job_secretary_not_institution(self):
        self.assertEqual(format_rows(("Puesto", "institucion"), [("SECRETARIA EJECUTIVA", "SECRETARIA DE EDUCACION")]),
                         (("Secretaria Ejecutiva", "Secretaría de Educación"),))

    def test_only_selected_columns(self):
        headers = ("ID", "Emp-Inst", "Puesto", "F-Fin", "Sueldo", "Sueldo neto", "Concepto sueldo", "Fuente(s)", "Observaciones", "Nivel tabular")
        original = ("T1", "COMISION DE EDUCACION", "DIRECTOR GENERAL", date(2026, 12, 15), Decimal("30000.00"), Decimal("25480.35"), "RUSP: sueldo base + compensación", "SINAVID / RUSP", "UR ORIGINAL", "O23")
        result, = format_rows(headers, (original,))
        self.assertEqual(result[:3], ("T1", "Comisión de Educación", "Director General"))
        self.assertEqual(result[3:], original[3:])
        self.assertEqual(original[1], "COMISION DE EDUCACION")

    def test_extraction_labels_and_preserved_codes(self):
        headers = ("fila_origen", "institucion", "pagaduria", "nombre_puesto", "tipo_contratacion", "id_ur", "codigo_presupuestal")
        original = (2, "INSTITUTO DE INVESTIGACION", "PAGADURIA CENTRAL", "TECNICO", "CONTRATACION EVENTUAL", "001", "X-001A")
        self.assertEqual(format_rows(headers, [original]), ((2, "Instituto de Investigación", "Pagaduría Central", "Técnico", "Contratación Eventual", "001", "X-001A"),))

    def test_unknown_words_not_replaced(self):
        self.assertEqual(format_rows(("Emp-Inst",), [("INSTITUTO ZAPOTEC XochiTech",)]),
                         (("Instituto Zapotec XochiTech",),))

    def test_blank_and_unusual_values(self):
        rows = [(None,), ("",), ("  ",), ("=SUM(A1)",), ("info@ejemplo.mx",), (123,)]
        self.assertEqual(format_rows(("Puesto",), rows), tuple(rows))

    def test_idempotent(self):
        headers = ("Puesto", "Emp-Inst")
        first = format_rows(headers, [("JEFE(A) DE DIRECION", "SECRETARIA DE ECONOMIA (SE)")])
        self.assertEqual(format_rows(headers, first), first)

    def test_extra_spaces_and_terminal_punctuation(self):
        self.assertEqual(format_rows(("Puesto", "Emp-Inst"), [
            ("  JEFE(A)\tDE  DEPARTAMETO.  ", "COMISION  DE  EDUCACION,"),
            ("DIRECTOR", "EMPRESA S.A. DE C.V."),
        ]), (("Jefe(a) de Departamento", "Comisión de Educación"),
             ("Director", "Empresa S.A. de C.V.")))

    def test_empty(self):
        self.assertEqual(format_rows(("Puesto",), []), ())


if __name__ == "__main__":
    unittest.main()
