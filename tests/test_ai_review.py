from datetime import date
from types import SimpleNamespace as NS
import unittest
from extractor_sinavid.reconciliation.ai_review import ReviewAssistant
from extractor_sinavid.reconciliation.engine import consolidate
from extractor_sinavid.domain.models import Result
from extractor_sinavid.rusp.records import RuspData

class ReviewTests(unittest.TestCase):
    def test_scores_cached_and_finite(self):
        calls = []
        def model(a, b):
            calls.append((a, b))
            return .95
        assistant = ReviewAssistant(model)
        self.assertEqual(assistant.scores("secretaria salud", "secretaria de salud"),
                         assistant.scores("secretaria de salud", "secretaria salud"))
        self.assertEqual(len(calls), 1)

    def test_model_failure_falls_back(self):
        def fail(a, b):
            raise RuntimeError()
        assistant = ReviewAssistant(fail)
        lex, sem = assistant.scores("secretaria salud", "secretaria de salud")
        self.assertGreater(lex, .8)
        self.assertIsNone(sem)
        self.assertTrue(assistant.warning)

    def test_candidate_does_not_create_link(self):
        d = date(2025, 1, 1)
        ep = NS(start=d, end=d, institution="SECRETARIA DE SALUD", members=[NS(ref="S1")])
        block = NS(start=d, end=d, first=NS(institution="SECRETARIA SALUD"), reports=[NS(ref="R2")])
        link = NS(episode=None, block=block)
        issues = ReviewAssistant(lambda a,b: .95).review([ep], [], [link])
        self.assertEqual(issues[0][0], "IA_CANDIDATO_INSTITUCION")
        self.assertIsNone(link.episode)
        self.assertEqual(ReviewAssistant().review([ep], [], [NS(episode=ep,block=block)]), [])

    def test_baseline_unchanged_on_empty_input(self):
        d = date(2025, 1, 1)
        original = consolidate(Result(), RuspData((), (), ()), d)
        enhanced = consolidate(Result(), RuspData((), (), ()), d, reviewer=ReviewAssistant())
        self.assertEqual(original.rows, enhanced.rows)
        self.assertEqual(original.events, enhanced.events)
        self.assertEqual(original.evidence, enhanced.evidence)
