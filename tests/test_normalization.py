from datetime import date
from decimal import Decimal
import unittest

from extractor_sinavid.common.text_normalization import (
    comparison_key, identifier_key, position_key, correct_word,
)
from extractor_sinavid.reconciliation.models import HEADERS, EVIDENCE_HEADERS
from extractor_sinavid.presentation.text_format import format_rows
from extractor_sinavid.rusp.formatting import normalized
from extractor_sinavid.rusp.models import RuspPeriod
from extractor_sinavid.sinavid.movements import detect_movements
from test_trajectory import D, contribution, record, run, row_dicts


class ComparisonKeys(unittest.TestCase):
    def test_spaces_punctuation_and_accents(self):
        for value in (" DIRECCIÓN  GENERAL. ", "Dirección General",
                      "DIRECCION,GENERAL", "DIRECCIÓN\t\nGENERAL",
                      "DIRECCIO\u0301N\u00a0GENERAL"):
            with self.subTest(value=value):
                self.assertEqual(comparison_key(value), "direccion general")
        self.assertEqual(comparison_key(None), "")
        self.assertEqual(comparison_key(" . , "), "")

    def test_enye_and_legacy_headers(self):
        self.assertEqual(comparison_key("AÑO"), comparison_key("AN\u0303O"))
        self.assertNotEqual(comparison_key("AÑO"), comparison_key("ANO"))
        self.assertEqual(normalized("AÑO"), "ano")

    def test_role_and_explicit_typos(self):
        for value in ("JEFE(A) DE DEPARTAMETO.", "JEFA DE DEPARTAMENTO",
                      "Jefe, de Departamento"):
            self.assertEqual(position_key(value), "jefe de departamento")
        self.assertNotEqual(position_key("Director de Área"), position_key("Subdirector de Área"))
        self.assertEqual(correct_word("informacon"), "información")
        self.assertEqual(comparison_key("ZAPOTEC"), "zapotec")

    def test_codes_do_not_lose_punctuation(self):
        self.assertNotEqual(identifier_key("N.21"), identifier_key("N21"))
        self.assertNotEqual(identifier_key("X,1"), identifier_key("X1"))

    def test_legacy_rusp_keys(self):
        def period(institution, role):
            return RuspPeriod("persona", institution, role, "", D("2025-01-01"),
                              D("2025-01-15"), Decimal("1000"))
        self.assertEqual(period("COMISIÓN, GENERAL", "JEFA DE DEPARTAMENTO").employment,
                         period("COMISION GENERAL.", "JEFE(A) DE DEPARTAMETO").employment)


class Reconciliation(unittest.TestCase):
    def test_rusp_and_sinavid_variants_consolidate_and_keep_evidence(self):
        periods = [
            contribution("2025-01-01", "2025-01-15", inst="DIRECCIÓN, GENERAL.", unit="PAGADURÍA  CENTRAL"),
            contribution("2025-01-16", "2025-01-31", inst="Direccion General", unit="Pagaduria, Central."),
        ]
        records = [
            record(2025, 1, 2, institucion="DIRECCION GENERAL",
                   nombre_puesto="SUBDIRECTOR(A) DE ADMINISTRACION", tipo_plaza="ESTRUCTURA"),
            record(2025, 2, 1, institucion="DIRECCIÓN, GENERAL.",
                   nombre_puesto="SUBDIRECTOR(A)  DE  ADMINSTRACION.", tipo_plaza="ESTRUCTURA."),
        ]
        result = run(periods, records)
        row, = row_dicts(result)
        self.assertEqual(row["Fuente(s)"], "SINAVID / RUSP")
        self.assertEqual(row["F-Ini"], D("2025-01-01"))
        self.assertEqual(row["F-Fin"], D("2025-01-31"))
        self.assertEqual(row["Sueldo"], Decimal("10000.00"))
        visible, = format_rows(HEADERS, result.rows)
        shown = dict(zip(HEADERS, visible))
        self.assertEqual(shown["Puesto"], "Subdirector(a) de Administración")
        self.assertEqual(shown["Emp-Inst"], "Dirección, General")
        self.assertEqual(row["Puesto"], "SUBDIRECTOR(A)  DE  ADMINSTRACION.")
        evidence = [dict(zip(EVIDENCE_HEADERS, e)) for e in result.evidence]
        self.assertIn("DIRECCIÓN, GENERAL.", [e["institucion"] for e in evidence])
        self.assertIn("SUBDIRECTOR(A)  DE  ADMINSTRACION.", [e["puesto"] for e in evidence])

    def test_same_name_different_level_stays_separate(self):
        result = run([contribution("2025-01-01", "2025-01-31")],
                     [record(2025, 1, 2, nivel_tab_pagado="N.21"),
                      record(2025, 2, 1, nivel_tab_pagado="N21")])
        self.assertEqual(len(result.rows), 2)

    def test_actual_role_change_stays_separate(self):
        result = run([contribution("2025-01-01", "2025-01-31")],
                     [record(2025, 1, 2, nombre_puesto="DIRECTOR GENERAL."),
                      record(2025, 2, 1, nombre_puesto="SUBDIRECTOR GENERAL")])
        self.assertEqual(len(result.rows), 2)

    def test_gap_remains_uncovered_by_rusp(self):
        result = run([contribution("2025-01-01", "2025-02-15")],
                     [record(2025, 1, 2, nombre_puesto="JEFE DE DEPARTAMENTO."),
                      record(2025, 2, 2, nombre_puesto="JEFA DE DEPARTAMETO")])
        self.assertTrue(any(r["Fuente(s)"] == "SINAVID" and r["F-Ini"] == D("2025-01-16")
                            for r in row_dicts(result)))

    def test_sinavid_movements_ignore_formatting_variants(self):
        movements = detect_movements([
            contribution("2025-01-01", "2025-01-15", inst="DIRECCIÓN GENERAL.", unit="PAGADURÍA CENTRAL"),
            contribution("2025-01-16", "2025-01-31", inst="DIRECCION, GENERAL", unit="PAGADURIA  CENTRAL."),
        ])
        movement, = movements
        self.assertNotIn("CAMBIO_INSTITUCION", movement.event_types)
        self.assertNotIn("CAMBIO_PAGADURIA", movement.event_types)

    def test_current_employment_normalized(self):
        result = run([contribution("2025-01-01", None, inst="DEPENDENCIA, FICTICIA.")],
                     [record(2025, 1, 2)], "2025-01-20")
        row, = row_dicts(result)
        self.assertEqual(row["F-Fin"], "A LA FECHA")
        self.assertEqual(row["Fuente(s)"], "SINAVID / RUSP")


if __name__ == "__main__":
    unittest.main()
