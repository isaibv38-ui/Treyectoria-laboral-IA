from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory
import json
import unittest

from extractor_sinavid.domain.models import Result
from extractor_sinavid.reconciliation.catalogo_institucional import (
    CatalogoInstitucional, FILENAME,
)
from extractor_sinavid.reconciliation.engine import consolidate
from extractor_sinavid.reconciliation.normalization import Equivalence
from extractor_sinavid.rusp.records import FIELDS, parse_rows
from test_trajectory import contribution, record, row_dicts

D = date.fromisoformat
SOURCE = Path(__file__).resolve().parents[1] / "config" / FILENAME


class CatalogoTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.catalog = CatalogoInstitucional.read(SOURCE)

    def test_full_catalog_and_historical_lookup(self):
        self.assertEqual(len({e.ramo for e in self.catalog.entries}), 55)
        self.assertEqual(self.catalog.lookup("27", 2003).siglas, "SECODAM")
        self.assertEqual(self.catalog.lookup("27", 2024).siglas, "SFP")
        self.assertEqual(self.catalog.lookup("27", 2025).siglas, "SABG")
        self.assertEqual(self.catalog.lookup("32", 2010).siglas, "TFJFA")
        self.assertEqual(self.catalog.lookup("9", 2021).siglas, "SCT")
        self.assertIsNone(self.catalog.lookup("36", 2016))
        self.assertIsNone(self.catalog.lookup("27", 2027))

    def test_reverse_lookup_names_and_siglas(self):
        e = self.catalog.lookup("09", 2024)
        for name in ("SICT", "S.I.C.T.", "Infraestructura, Comunicaciones y Transportes",
                     "SECRETARÍA  DE INFRAESTRUCTURA, COMUNICACIONES Y TRANSPORTES."):
            self.assertEqual(self.catalog.search(name, 2024), (e,))
        self.assertEqual(self.catalog.search("SCT", 2024), ())

    def test_ambiguous_alias_rejected(self):
        raw = {"metadata": {"ejercicio_de_corte": 2026}, "ramos": [
            {"id_ramo": code, "tipo": "Administrativo",
             "historial": [{"nombre": name, "siglas": "XYZ", "inicio": 2020, "fin": None}]}
            for code, name in (("01", "Entidad A"), ("02", "Entidad B"))]}
        with TemporaryDirectory() as directory:
            path = Path(directory) / "test.json"
            path.write_text(json.dumps(raw), encoding="utf-8")
            c = CatalogoInstitucional.read(path)
            self.assertEqual(len(c.search("XYZ", 2025)), 2)
            self.assertFalse(c.match("XYZ", "Entidad B", "02", 2025,
                                     D("2025-01-01"), D("2025-01-15")))
            raw["ramos"][1]["id_ramo"] = "01"
            path.write_text(json.dumps(raw), encoding="utf-8")
            with self.assertRaises(ValueError):
                CatalogoInstitucional.read(path)

    def test_overlapping_years_rejected(self):
        raw = {"metadata": {"ejercicio_de_corte": 2026}, "ramos": [
            {"id_ramo": "27", "tipo": "Administrativo", "historial": [
                {"nombre": "A", "siglas": "A", "inicio": 2020, "fin": 2025},
                {"nombre": "B", "siglas": "B", "inicio": 2025, "fin": None}]}]}
        with TemporaryDirectory() as directory:
            path = Path(directory) / "test.json"
            path.write_text(json.dumps(raw), encoding="utf-8")
            with self.assertRaises(ValueError):
                CatalogoInstitucional.read(path)

    def run_case(self, s, r, ramo, y=2025, *, catalog=True, equivalences=(), q=2):
        start, end = (f"{y}-01-01", f"{y}-01-15") if q == 2 else (
            f"{y-1}-12-16", f"{y-1}-12-31")
        return consolidate(
            Result(periods=[contribution(start, end, inst=s)]),
            parse_rows([FIELDS, record(y, 1, q, institucion=r, id_ramo=ramo)]),
            D(end), catalog=self.catalog if catalog else None,
            equivalences=equivalences)

    def test_automatic_alias_preserves_source_and_salary(self):
        result = self.run_case("SABG", "SECRETARÍA ANTICORRUPCIÓN Y BUEN GOBIERNO", "27")
        row, = row_dicts(result)
        self.assertEqual(row["Fuente(s)"], "SINAVID / RUSP")
        self.assertEqual(row["Emp-Inst"], "SECRETARÍA ANTICORRUPCIÓN Y BUEN GOBIERNO")
        self.assertEqual(row["Sueldo"], 10000)
        self.assertEqual(row["F-Ini"], D("2025-01-01"))
        self.assertEqual(row["F-Fin"], D("2025-01-15"))
        self.assertEqual(row["Confiabilidad"], "B")
        self.assertIn("Homologación institucional PEF: ramo 27, ejercicio 2025", row["Observaciones"])
        self.assertIn("SABG", [e[10] for e in result.evidence])

    def test_uses_original_rusp_year_not_adjusted(self):
        # Enero Q1 de 2025 cubre diciembre de 2024: denominación no simultánea.
        result = self.run_case("SFP", "SABG", "27", q=1)
        self.assertEqual(len(result.rows), 2)
        self.assertIn("CANDIDATO_HOMOLOGACION_PEF", [i[0] for i in result.issues])
        # En un año sin cambio de denominación, se admite la Q1.
        result = self.run_case("SFP", "Secretaría de la Función Pública", "27", y=2024, q=1)
        self.assertEqual(len(result.rows), 1)
        self.assertIn("ejercicio 2024", result.rows[0][9])

    def test_same_ramo_different_employer_not_linked(self):
        result = self.run_case("SABG", "TRANSPARENCIA PARA EL PUEBLO", "27")
        self.assertEqual({r["Fuente(s)"] for r in row_dicts(result)}, {"SINAVID", "RUSP"})
        self.assertIn("CANDIDATO_HOMOLOGACION_PEF", [i[0] for i in result.issues])

    def test_historical_name_is_review_only(self):
        result = self.run_case("SCT", "SICT", "09", 2025)
        self.assertEqual(len(result.rows), 2)
        self.assertIn("CANDIDATO_HOMOLOGACION_PEF", [i[0] for i in result.issues])

    def test_no_extrapolation_and_general_ramo(self):
        for s, r, code, y in (
            ("SABG", "Anticorrupción y Buen Gobierno", "27", 2027),
            ("ADEFAS", "Adeudos de Ejercicios Fiscales Anteriores", "30", 2025),
            ("PL", "Poder Legislativo", "01", 2025),
        ):
            with self.subTest(ramo=code, year=y):
                result = self.run_case(s, r, code, y)
                self.assertEqual(len(result.rows), 2)

    def test_cross_ramo_not_automatic(self):
        result = self.run_case("PGR", "FGR", "49", 2025)
        self.assertEqual(len(result.rows), 2)
        self.assertIn("CANDIDATO_HOMOLOGACION_PEF", [i[0] for i in result.issues])

    def test_approved_equivalence_precedence_and_restriction(self):
        eq = Equivalence("SABG", "OTRA INSTITUCIÓN", D("2025-01-01"), D("2025-12-31"),
                         "Validación documental", ramo="27")
        result = self.run_case("SABG", "Anticorrupción y Buen Gobierno", "27", equivalences=(eq,))
        self.assertEqual(len(result.rows), 2)
        result = self.run_case("SABG", "OTRA INSTITUCIÓN", "27", equivalences=(eq,))
        self.assertEqual(len(result.rows), 1)
        self.assertIn("Equivalencia aprobada", result.rows[0][9])

    def test_missing_catalog_preserves_previous_behavior(self):
        result = self.run_case("SABG", "Anticorrupción y Buen Gobierno", "27", catalog=False)
        self.assertEqual(len(result.rows), 2)
        direct = self.run_case("DEPENDENCIA FICTICIA", "DEPENDENCIA FICTICIA", "99")
        self.assertEqual(len(direct.rows), 1)

    def test_rusp_blocks_unchanged(self):
        periods = [
            record(2025, 1, 2, institucion="SICT", id_ramo="09"),
            record(2025, 2, 1, institucion="Infraestructura, Comunicaciones y Transportes", id_ramo="09"),
        ]
        data = parse_rows([FIELDS, *periods])
        old = consolidate(Result(), data, D("2025-01-31"))
        new = consolidate(Result(), data, D("2025-01-31"), catalog=self.catalog)
        self.assertEqual(old, new)
        self.assertEqual(len(new.rows), 2)


if __name__ == "__main__":
    unittest.main()
