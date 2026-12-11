import sys
import unittest
from pathlib import Path

import gi

gi.require_version("Gtk", "4.0")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from motion import SPRING_LANDING, SPRING_PANEL, SPRING_RESPONSE, spring_value


class MotionTest(unittest.TestCase):
    def test_preserves_the_same_frame_when_scrubbed_out_of_order(self):
        for spring in (SPRING_LANDING, SPRING_PANEL, SPRING_RESPONSE):
            with self.subTest(spring=spring):
                early = spring_value(0, 1, .4, *spring)
                self.assertAlmostEqual(spring_value(0, 1, 3.2, *spring), 1, places=7)
                self.assertEqual(spring_value(0, 1, .4, *spring), early)
                self.assertEqual(spring_value(0, 1, 0, *spring, reduced_motion=True), 1)
