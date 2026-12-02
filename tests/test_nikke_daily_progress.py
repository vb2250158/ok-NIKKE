from pathlib import Path
from types import SimpleNamespace
import sys
import unittest
from unittest.mock import Mock

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from nk_daily_progress import read_frame


class DailyProgressTests(unittest.TestCase):
    def setUp(self):
        self.frame = np.zeros((1080, 1920, 3), dtype=np.uint8)
        self.box = [(725, 425), (765, 425), (765, 445), (725, 445)]
        self.other = [(1200, 750), (1250, 750), (1250, 775), (1200, 775)]
        self.engine = Mock()

    def observe(self, rows, title="DAILY MISSION", score="30/100", confidence=.99):
        self.engine.return_value = SimpleNamespace(
            boxes=[box for box, _ in rows], txts=[text for _, text in rows]
        )
        self.engine.recognize_txt.return_value = SimpleNamespace(
            txts=[title, score], scores=[.99, confidence]
        )
        return read_frame(self.frame, self.engine)

    def test_daily_score_ignores_unrelated_completed_task(self):
        self.assertEqual(self.observe([(self.other, "100/100"), (self.box, "30/100")]), 30)

    def test_accepts_full_points_and_legitimate_overflow(self):
        for value in (0, 100, 110):
            token = f"{value}/100"
            with self.subTest(value=value):
                self.assertEqual(self.observe([(self.box, token)], score=token), value)

    def test_disagreement_cannot_mark_complete(self):
        self.assertIsNone(self.observe([(self.box, "100/100")], score="30/100"))

    def test_weekly_wrong_page_and_missing_counter(self):
        self.assertIsNone(self.observe([(self.box, "30/100")], title="WEEKLY MISSION"))
        self.assertIsNone(self.observe([(self.other, "100/100")]))

    def test_ambiguous_counter_and_low_confidence(self):
        self.assertIsNone(self.observe([(self.box, "30/100"), (self.box, "100/100")]))
        self.assertIsNone(self.observe([(self.box, "30/100")], confidence=.6))


if __name__ == "__main__":
    unittest.main()
