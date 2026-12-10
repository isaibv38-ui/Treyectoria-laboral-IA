from datetime import date
import unittest

from test_trajectory import run, record, contribution, row_dicts
from extractor_sinavid.reconciliation.current_employment import order_newest
from extractor_sinavid.reconciliation.models import HEADERS, EVIDENCE_HEADERS, Trajectory
from extractor_sinavid.presentation.trajectory_isr import OUTPUT_HEADERS, rows_with_isr
from extractor_sinavid.calculadora_isr import calcular_isr

D = date.fromisoformat


class CurrentEmployment(unittest.TestCase):
    def test_latest_salary_and_fiscal_year_from_evidence(self):
        result = run([contribution("2025-12-16", None)],
                     [record(2026, 1, 1)], "2026-01-10")
        row, = [dict(zip(OUTPUT_HEADERS, r)) for r in rows_with_isr(result)]
        self.assertEqual(row["F-Fin"], "A LA FECHA")
        self.assertEqual(row["Sueldo neto"], calcular_isr(row["Sueldo"], D("2025-12-31"))["neto_solo_isr"])
        evidence = [dict(zip(EVIDENCE_HEADERS, r)) for r in result.evidence]
        self.assertTrue(all(e["id_trayectoria"] == row["ID"] for e in evidence))
        self.assertEqual(next(e["termino_propuesto"] for e in evidence if e["fuente"] == "RUSP"), D("2025-12-31"))

    def test_different_latest_institution(self):
        result = run([contribution("2025-01-01", None)],
                     [record(2025, 1, 2), record(2025, 2, 2, institucion="OTRA")])
        self.assertIn("VIGENCIA_SINAVID_NO_VALIDADA", [r[0] for r in result.issues])
        self.assertTrue(any(r["Fuente(s)"] == "SINAVID" and r["F-Fin"] == "A LA FECHA" for r in row_dicts(result)))

    def test_latest_parallel_posts(self):
        result = run([contribution("2025-01-01", None)],
                     [record(2025, 1, 2), record(2025, 1, 2, nombre_puesto="DIRECTOR")])
        self.assertNotIn("VIGENCIA_SINAVID_VINCULADA", [r[0] for r in result.issues])

    def test_gap_before_open_record(self):
        result = run([contribution("2025-01-01", "2025-01-15"), contribution("2025-02-01", None)],
                     [record(2025, 1, 2)])
        self.assertNotIn("VIGENCIA_SINAVID_VINCULADA", [r[0] for r in result.issues])

    def test_no_rusp(self):
        result = run([contribution("2025-01-01", None)], [])
        row, = row_dicts(result)
        self.assertEqual(row["Puesto"], "No identificado")
        self.assertEqual(row["F-Fin"], "A LA FECHA")

    def test_sort_all_sources_and_missing_date(self):
        def row(ident, start, source):
            return tuple({"ID":ident, "F-Ini":start, "Fuente(s)":source}.get(h) for h in HEADERS)
        original = (row("A", D("2020-01-01"), "SINAVID"),
                    row("B", None, "IMSS"), row("C", D("2026-01-01"), "RUSP"),
                    row("D", D("2023-01-01"), "IMSS"))
        value = Trajectory(original, (), (), (), D("2026-12-31"))
        self.assertEqual([r[0] for r in order_newest(value).rows], ["C","D","A","B"])
        self.assertEqual(value.rows, original)
