from dataclasses import replace
import unittest

from bench.engine import Settings
from bench.timing_preview import TimingPlayback, TimingReference


class TimingPreviewTests(unittest.TestCase):
    def test_speed_shortens_both_delay_requirement_and_available_window(self):
        reference = TimingReference(speed=50, rotation=4, opens=1, closes=3)
        slow, fast = reference.estimate(50), reference.estimate(80)
        self.assertEqual(fast.rotation, 2.5)
        self.assertEqual(fast.opens, .625)
        self.assertEqual(fast.closes, 1.875)
        self.assertLess(fast.opens, slow.opens)
        self.assertLess(fast.closes-fast.opens, slow.closes-slow.opens)
        self.assertEqual(fast.maximum_feed(1), .875)

    def test_feed_can_finish_before_switch_but_overlap_returning_head(self):
        settings = Settings(mode="SWITCH", crank_speed=80, delay=700, feed=1300)
        estimate = TimingReference().estimate(80)
        self.assertIn("returning head", estimate.assessment(settings))
        self.assertIn("before", estimate.assessment(replace(settings, delay=400, feed=500)))
        self.assertIn("Fits", estimate.assessment(replace(settings, feed=1000)))

    def test_exact_feed_boundary_and_earlier_next_click(self):
        original = Settings(mode="SWITCH", hold=2000, delay=1000, feed=1500,
                            crank_speed=80, feed_speed=65)
        preview = TimingPlayback(original, TimingReference())
        preview.advance(2000)
        self.assertEqual(preview.engine.state, "RUN")
        preview.advance(1000)
        self.assertTrue(preview.engine.feed_on)
        preview.advance(1500)
        self.assertEqual(preview.engine.error, "NONE")
        # Exactly at the boundary the feed has finished; no extra margin remains.
        self.assertEqual(preview.engine.state, "HOLD")
        self.assertEqual(original.revolution, 4000)
        shorter = TimingPlayback(original, TimingReference(rotation=3.2, opens=.8, closes=2.4))
        shorter.advance(4000)
        self.assertEqual(shorter.engine.error, "FEED_WINDOW")
        self.assertEqual(shorter.engine.feed_elapsed, 1000)
        self.assertFalse(shorter.engine.crank_on)
        self.assertFalse(shorter.engine.feed_on)

    def test_valid_preview_cycles_and_chunking(self):
        settings = Settings(mode="SWITCH", hold=2000, delay=700, feed=1000,
                            crank_speed=80, target=2)
        big, small = (TimingPlayback(settings, TimingReference()) for _ in range(2))
        big.advance(11000)
        for _ in range(1100):
            small.advance(10)
        self.assertEqual(big.snapshot(), small.snapshot())
        self.assertEqual(big.engine.state, "COMPLETE")
        self.assertEqual(big.engine.completed, 2)

    def test_invalid_reference_and_unrepresentable_speed(self):
        for reference in (TimingReference(speed=0), TimingReference(rotation=float("nan")),
                          TimingReference(opens=3, closes=1), TimingReference(closes=4)):
            with self.assertRaises(ValueError):
                reference.estimate(50)
        with self.assertRaises(ValueError):
            TimingPlayback(Settings(crank_speed=1), TimingReference())


if __name__ == "__main__":
    unittest.main()
