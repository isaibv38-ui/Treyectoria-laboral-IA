from datetime import date
from decimal import Decimal
import unittest
from unittest.mock import patch

# Ejecuta también las pruebas originales de la calculadora en unittest discover.
from extractor_sinavid.calculadora_isr import PruebasISR, calcular_isr
from extractor_sinavid.presentation.trajectory_isr import OUTPUT_HEADERS, rows_with_isr
from extractor_sinavid.reconciliation.models import HEADERS, Trajectory

NET = OUTPUT_HEADERS.index("Sueldo neto")


def row(salary=Decimal("30000.00"), end=date(2026, 12, 15),
        concept="RUSP: sueldo base + compensación", source="RUSP"):
    values = {"ID": "T1", "F-Ini": date(2014, 1, 1), "F-Fin": end,
              "Sueldo": salary, "Concepto sueldo": concept, "Fuente(s)": source}
    return tuple(values.get(header) for header in HEADERS)


def trajectory(*rows, cutoff=date(2026, 12, 31)):
    return Trajectory(rows, (), (), (), cutoff)


class TrajectoryISR(unittest.TestCase):
    def test_only_one_new_column_after_salary(self):
        self.assertEqual(NET, HEADERS.index("Sueldo") + 1)
        self.assertEqual(OUTPUT_HEADERS[:NET] + OUTPUT_HEADERS[NET + 1:], HEADERS)

    def test_rusp_monthly_preserves_original(self):
        original = row()
        value = trajectory(original)
        result, = rows_with_isr(value)
        self.assertEqual(result[:NET] + result[NET + 1:], original)
        self.assertEqual(value.rows, (original,))
        self.assertEqual(len(result), len(OUTPUT_HEADERS))
        self.assertEqual(result[NET], Decimal("25480.35"))

    def test_combined_sources_uses_rusp_salary(self):
        result, = rows_with_isr(trajectory(row(source="SINAVID / RUSP")))
        self.assertEqual(result[NET], Decimal("25480.35"))

    def test_sinavid_and_incomplete_do_not_call_calculator(self):
        value = trajectory(row(concept="SINAVID: sueldo básico cotizable", source="SINAVID"),
                           row(concept="SINAVID: sueldo básico cotizable", source="SINAVID / RUSP"),
                           row(None, concept="RUSP: incompleto"), row(None))
        with patch("extractor_sinavid.presentation.trajectory_isr.calcular_isr") as calculate:
            self.assertTrue(all(result[NET] is None for result in rows_with_isr(value)))
            calculate.assert_not_called()

    def test_uses_f_fin_not_start_or_cutoff(self):
        for end in (date(2018, 12, 31), date(2024, 4, 30), date(2024, 5, 1),
                    date(2026, 1, 15), date(2026, 2, 15)):
            with self.subTest(end=end):
                salary = Decimal("5000.00")
                result, = rows_with_isr(trajectory(row(salary, end)))
                expected = calcular_isr(salary, end, "MENSUAL")
                self.assertEqual(result[NET], expected["neto_solo_isr"])

    def test_no_date_does_not_infer_year(self):
        for end in ("A LA FECHA", None, "fecha inválida"):
            with self.subTest(end=end):
                original = row(end=end)
                result, = rows_with_isr(trajectory(original))
                self.assertIsNone(result[NET])
                self.assertEqual(result[:NET] + result[NET + 1:], original)

    def test_unsupported_or_invalid_does_not_stop_other_rows(self):
        value = trajectory(row(end=date(2013, 12, 31)), row(end=date(2027, 1, 1)),
                           row(Decimal("-1")), row(Decimal("NaN")), row())
        results = rows_with_isr(value)
        self.assertTrue(all(result[NET] is None for result in results[:4]))
        self.assertEqual(results[-1][NET], Decimal("25480.35"))

    def test_zero_is_not_missing(self):
        result, = rows_with_isr(trajectory(row(Decimal("0.00"))))
        self.assertEqual(result[NET], Decimal("0.00"))

    def test_empty(self):
        self.assertEqual(rows_with_isr(trajectory()), ())


if __name__ == "__main__":
    unittest.main()
