import unittest
from datetime import date
from decimal import Decimal
from trajectory_ai.core import Record,compare_positions,review_pairs,cross_sources

class CoreTests(unittest.TestCase):
    def test_hierarchy(self):
        self.assertEqual(compare_positions("DIRECTOR GENERAL","SUBDIRECTOR GENERAL")["status"],"diferente")
    def test_typo(self):
        self.assertEqual(compare_positions("SUBDIRETOR DE AREA","SUBDIRECTOR DE ÁREA")["status"],"coincidencia textual")
    def test_gap(self):
        a=Record("RUSP","A",date(2020,1,1),date(2020,1,15),salary=Decimal("100"))
        b=Record("RUSP","A",date(2020,1,16),date(2020,1,31),salary=Decimal("150"))
        result=review_pairs([b,a])[0]
        self.assertEqual(result["dias_sin_registro"],0)
        self.assertEqual(result["variacion_salarial"],0.5)
    def test_cross(self):
        a=Record("RUSP","A",date(2020,1,1),date(2020,1,15))
        b=Record("IMSS","A",date(2020,1,15),date(2020,1,31))
        self.assertEqual(cross_sources([a,b])[0]["dias_solapados"],1)
