from datetime import date
from decimal import Decimal
import tempfile
from pathlib import Path
import unittest
import csv

from extractor_sinavid.domain.models import Period, Result
from extractor_sinavid.rusp.records import FIELDS, fortnight_dates, parse_rows, money
from extractor_sinavid.reconciliation.engine import consolidate
from extractor_sinavid.reconciliation.models import HEADERS, EVENT_HEADERS, ISSUE_HEADERS, EVIDENCE_HEADERS
from extractor_sinavid.infrastructure.csv_table import export_csv

D = date.fromisoformat
INST = "DEPENDENCIA FICTICIA"


def record(y, m, q, **kwargs):
    data = dict(anio=y, mes=m, quincena=q, id_ramo="99", institucion=INST,
                id_ur_reportada="100", ur_reportada="UNIDAD FICTICIA",
                nombre_puesto="JEFE(A) DE DEPARTAMENTO", nivel_tab_pagado="O23",
                codigo_presupuestal="X1", tipo_plaza="Estructura",
                tipo_personal="Mando", tipo_contratacion="Confianza",
                sueldo_base_tab="9000.00", compensacion_garantizada="1000.00",
                fecha_alta_ultimo_puesto="01/01/2025")
    data.update(kwargs)
    return tuple(data.get(k, "") for k in FIELDS)


def contribution(a, b, amount="9000.00", inst=INST, unit="PAGADURIA"):
    return Period(inst, D(a), D(b) if b else None, 1, "", Decimal(amount), unit)


def run(periods, records, cutoff="2025-12-31"):
    data = parse_rows([FIELDS, *records])
    result = consolidate(Result(periods=periods), data, D(cutoff))
    for headers, rows in ((HEADERS, result.rows), (EVENT_HEADERS, result.events),
                          (ISSUE_HEADERS, result.issues), (EVIDENCE_HEADERS, result.evidence)):
        assert all(len(r) == len(headers) for r in rows)
    return result


def row_dicts(result):
    return [dict(zip(HEADERS, r)) for r in result.rows]


class Dates(unittest.TestCase):
    def test_rules(self):
        for y, m, q, start, end in (
            (2025, 1, 1, "2024-12-16", "2024-12-31"),
            (2025, 1, 2, "2025-01-01", "2025-01-15"),
            (2025, 3, 1, "2025-02-16", "2025-02-28"),
            (2024, 3, 1, "2024-02-16", "2024-02-29"),
            (2025, 3, 2, "2025-03-01", "2025-03-15"),
            (2025, 5, 1, "2025-04-16", "2025-04-30"),
        ):
            with self.subTest(year=y, month=m, q=q):
                self.assertEqual(fortnight_dates(y, m, q), (D(start), D(end)))

    def test_invalid(self):
        for args in ((2025, 0, 1), (2025, 13, 1), (2025, 1, 3)):
            with self.assertRaises(ValueError):
                fortnight_dates(*args)

    def test_money(self):
        self.assertEqual(money("0"), Decimal("0.00"))
        self.assertEqual(money("$1,234.56"), Decimal("1234.56"))
        self.assertIsNone(money(""))
        self.assertIsNone(money("no aplica"))


class TrajectoryRules(unittest.TestCase):
    def test_salary_latest_not_maximum_and_same_row(self):
        records = [
            record(2025, 2, 1, sueldo_base_tab="8000", compensacion_garantizada="500",
                   ur_reportada="CIERRE", fecha_ingreso_apf="01/01/2020"),
            record(2025, 1, 2, sueldo_base_tab="20000", compensacion_garantizada="5000",
                   ur_reportada="ANTERIOR"),
        ]
        result = run([contribution("2025-01-01", "2025-01-31")], records)
        rows = row_dicts(result)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["Sueldo"], Decimal("8500.00"))
        self.assertEqual(rows[0]["UR reportada"], "CIERRE")
        self.assertEqual(rows[0]["Fecha ingreso APF"], "01/01/2020")

    def test_sinavid_only(self):
        result = run([contribution("2025-01-01", "2025-01-31", "100"),
                      contribution("2025-02-01", "2025-02-28", "120")], [])
        rows = row_dicts(result)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["Puesto"], "No identificado")
        self.assertEqual(rows[0]["Sueldo"], Decimal("120"))
        self.assertEqual(rows[0]["Fuente(s)"], "SINAVID")

    def test_missing_rusp_salary_no_fallback(self):
        result = run([contribution("2025-01-01", "2025-01-15")],
                     [record(2025, 1, 2, compensacion_garantizada="")])
        row = row_dicts(result)[0]
        self.assertIsNone(row["Sueldo"])
        self.assertIn("incompleto", row["Concepto sueldo"])

    def test_zero_compensation(self):
        result = run([contribution("2025-01-01", "2025-01-15")],
                     [record(2025, 1, 2, compensacion_garantizada="0")])
        self.assertEqual(row_dicts(result)[0]["Sueldo"], Decimal("9000.00"))

    def test_gap_not_filled(self):
        result = run([contribution("2025-01-01", "2025-02-15")],
                     [record(2025, 1, 2), record(2025, 2, 2)])
        rows = row_dicts(result)
        self.assertEqual(len(rows), 3)
        self.assertEqual(rows[1]["Fuente(s)"], "SINAVID")
        self.assertEqual(rows[1]["F-Ini"], D("2025-01-16"))
        self.assertEqual(rows[1]["F-Fin"], D("2025-01-31"))

    def test_reentry_same_salary(self):
        result = run([contribution("2025-01-01", "2025-01-15"),
                      contribution("2025-02-01", "2025-02-15")],
                     [record(2025, 1, 2), record(2025, 2, 2,
                                               fecha_alta_ultimo_puesto="01/02/2025")])
        self.assertEqual(len(result.rows), 2)

    def test_late_change_new_alta(self):
        periods = [contribution("2025-01-01", "2025-01-31"),
                   contribution("2025-02-01", "2025-04-30", "11000")]
        old = [record(2025, 1, 2), record(2025, 2, 1), record(2025, 2, 2),
               record(2025, 3, 1), record(2025, 3, 2)]
        new = dict(nombre_puesto="SUBDIRECTOR", nivel_tab_pagado="N22",
                   fecha_alta_ultimo_puesto="01/02/2025", sueldo_base_tab="11000")
        result = run(periods, [*old, record(2025, 4, 1, **new),
                               record(2025, 4, 2, **new), record(2025, 5, 1, **new)])
        rows = row_dicts(result)
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0]["F-Fin"], D("2025-01-31"))
        self.assertEqual(rows[1]["F-Ini"], D("2025-02-01"))
        self.assertEqual(rows[1]["Confiabilidad"], "B")
        self.assertIn("DESFASE_CONCILIADO", [r[0] for r in result.issues])
        self.assertEqual(len({r[1] for r in result.evidence}), 10)

    def test_contract_no_salary_change(self):
        period = [contribution("2025-01-01", "2025-01-15"),
                  contribution("2025-01-16", "2025-02-15")]
        records = [record(2025, 1, 2), record(2025, 2, 1, tipo_plaza="Eventual",
                      tipo_contratacion="Eventual", fecha_alta_ultimo_puesto="16/01/2025"),
                   record(2025, 2, 2, tipo_plaza="Eventual",
                      tipo_contratacion="Eventual", fecha_alta_ultimo_puesto="16/01/2025")]
        result = run(period, records)
        rows = row_dicts(result)
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0]["Sueldo"], rows[1]["Sueldo"])
        self.assertEqual(rows[1]["Tipo de plaza"], "Eventual")

    def test_closing_duplicates_with_conflict(self):
        result = run([contribution("2025-01-01", "2025-01-15")],
                     [record(2025, 1, 2), record(2025, 1, 2, sueldo_base_tab="9999")])
        self.assertIsNone(row_dicts(result)[0]["Sueldo"])
        self.assertIn("CIERRE_RUSP_AMBIGUO", [r[0] for r in result.issues])
        self.assertEqual(len({r[1] for r in result.evidence}), 3)

    def test_closing_name_only_duplicate(self):
        result = run([contribution("2025-01-01", "2025-01-15")],
                     [record(2025, 1, 2), record(2025, 1, 2, ur_reportada="OTRO NOMBRE")])
        self.assertEqual(row_dicts(result)[0]["Sueldo"], Decimal("10000.00"))
        self.assertIn("MULTIPLES_FILAS_RUSP", [r[0] for r in result.issues])

    def test_institution_conflict(self):
        result = run([contribution("2025-01-01", "2025-01-15", inst="OTRA DEPENDENCIA")],
                     [record(2025, 1, 2)])
        self.assertEqual({r["Fuente(s)"] for r in row_dicts(result)}, {"SINAVID", "RUSP"})

    def test_parallel_contracts(self):
        result = run([contribution("2025-01-01", "2025-01-15")],
                     [record(2025, 1, 2), record(2025, 1, 2, tipo_plaza="Eventual",
                                               tipo_contratacion="Eventual")])
        self.assertEqual(len(result.rows), 2)
        self.assertIn("ESTADOS_RUSP_SUPERPUESTOS", [r[0] for r in result.issues])
        self.assertTrue(all(r["Confiabilidad"] == "E" for r in row_dicts(result)))

    def test_open_linked_to_latest_rusp(self):
        result = run([contribution("2025-01-01", None)],
                     [record(2025, 1, 2)], "2025-01-20")
        rows = row_dicts(result)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["Puesto"], "JEFE(A) DE DEPARTAMENTO")
        self.assertEqual(rows[0]["F-Fin"], "A LA FECHA")
        self.assertIn("15/01/2025", rows[0]["Observaciones"])
        self.assertIn("VIGENCIA_SINAVID_VINCULADA", [r[0] for r in result.issues])

    def test_invalid_row_retained(self):
        data = parse_rows([FIELDS, record(2025, 13, 2)])
        self.assertEqual(len(data.raw_rows), 1)
        self.assertEqual(len(data.reports), 0)


class Export(unittest.TestCase):
    def test_csv_and_formula_protection(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "out.csv"
            export_csv(path, ("a", "b", "c"), [(D("2025-01-01"), "=1+1", Decimal("0.00"))])
            with path.open(encoding="utf-8-sig", newline="") as stream:
                self.assertEqual(list(csv.reader(stream)), [
                    ["a", "b", "c"], ["2025-01-01", "'=1+1", "0.00"]])
            with self.assertRaises(FileExistsError):
                export_csv(path, ("a",), [(1,)])


if __name__ == "__main__":
    unittest.main()
