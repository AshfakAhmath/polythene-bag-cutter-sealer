import unittest
from bench.engine import Engine, Settings


class EngineTests(unittest.TestCase):
    def test_repeat_click_does_not_restart_hold_or_count_cycle(self):
        e=Engine(Settings(mode='SWITCH',hold=2000,switch_guard=500));e.start(True)
        e.advance(50,False);e.advance(0,True)
        self.assertEqual(e.state,'HOLD');self.assertEqual(e.elapsed,50)
        self.assertEqual(e.ignored_switch,1)
        e.advance(1950,True)
        self.assertEqual(e.state,'RUN');self.assertEqual(e.repeat_remaining,500)
        self.assertEqual(e.completed,0)

    def test_repeat_after_restart_consumed_not_deferred_until_gap_expires(self):
        e=Engine(Settings(mode='SWITCH',hold=200,feed_enabled=False,switch_guard=500));e.start(True)
        e.advance(200,True);e.advance(100,False);e.advance(0,True)
        self.assertEqual(e.state,'RUN');self.assertTrue(e.crank_on)
        self.assertEqual(e.ignored_switch,1)
        e.advance(500,True);e.advance(0,True)
        self.assertEqual(e.state,'RUN')
        e.advance(0,False);e.advance(0,True)
        self.assertEqual(e.state,'HOLD')

    def test_ignored_raw_press_still_blocks_feed_and_actual_runtime_completes(self):
        e=Engine(Settings(mode='SWITCH',hold=200,delay=100,feed=200,switch_guard=1000));e.start(True)
        e.advance(200,True);e.advance(100,False)
        self.assertTrue(e.feed_on)
        e.advance(0,True);self.assertFalse(e.feed_on);self.assertTrue(e.crank_on)
        e.advance(100,True);e.advance(0,False)
        e.advance(200,False)
        self.assertEqual(e.elapsed,400)
        self.assertEqual(e.feed_elapsed,200);self.assertFalse(e.feed_on)
        e.advance(600,False);e.advance(0,True)
        self.assertEqual(e.state,'HOLD');self.assertEqual(e.error,'NONE')

    def test_late_release_no_longer_truncates_feed(self):
        e=Engine(Settings(mode='SWITCH',hold=2000,delay=600,feed=1000));e.start(True)
        e.advance(2000,True);e.advance(800,True)
        e.advance(0,False);e.advance(1000,False)
        self.assertEqual(e.feed_elapsed,1000)
        self.assertEqual(e.elapsed,1800)
        e.advance(2000,False);e.advance(0,True)
        self.assertEqual(e.state,'HOLD')

    def test_genuine_early_click_outside_gap_still_faults(self):
        e=Engine(Settings(mode='SWITCH',hold=200,switch_guard=500));e.start(True)
        e.advance(200,True);e.advance(600,False);e.advance(0,True)
        self.assertEqual(e.error,'FEED_WINDOW')

    def test_continuous_stuck_time_measured_from_ignored_press(self):
        e=Engine(Settings(mode='SWITCH',hold=200,feed_enabled=False,switch_guard=1000));e.start(True)
        e.advance(200,True);e.advance(800,False);e.advance(0,True)
        e.advance(999,True)
        self.assertEqual(e.state,'RUN')
        e.advance(1,True);self.assertEqual(e.error,'SWITCH_STUCK')

    def test_guard_pause_reset_and_validation(self):
        e=Engine(Settings(mode='SWITCH',switch_guard=500));e.start(True)
        e.advance(3000,True);e.advance(100,False);e.pause()
        before=e.repeat_remaining;e.advance(10000,False)
        self.assertEqual(e.repeat_remaining,before)
        e.resume();e.advance(0,True);self.assertEqual(e.ignored_switch,1)
        e.reset();self.assertEqual(e.ignored_switch,0);self.assertEqual(e.repeat_remaining,0)
        for value in (-1,1001,True,.5):
            with self.assertRaises(ValueError):Settings(switch_guard=value).validate()

    def test_parallel_schedule_and_quantity(self):
        e=Engine(Settings(target=2)); e.start()
        e.advance(2000)
        self.assertEqual(e.state,"HOLD")
        self.assertEqual(e.completed,0)
        e.advance(3000)
        self.assertEqual(e.state,"RUN")
        e.advance(1000)
        self.assertTrue(e.feed_on); self.assertTrue(e.crank_on)
        e.advance(1000)
        self.assertFalse(e.feed_on); self.assertTrue(e.crank_on)
        self.assertEqual(e.feed_elapsed,1000)
        e.advance(2000+3000)
        self.assertEqual(e.completed,1)
        e.advance(4000+3000)
        self.assertEqual(e.state,"COMPLETE")
        self.assertEqual(e.completed,2)
        self.assertFalse(e.feed_on); self.assertFalse(e.crank_on)

    def test_pause_stop_and_latched_fault(self):
        e=Engine(); e.start(); e.advance(6500); e.pause()
        before=e.snapshot(); e.advance(10000)
        self.assertEqual(e.snapshot(),before)
        self.assertFalse(e.feed_on); self.assertFalse(e.crank_on)
        e.resume(); self.assertTrue(e.feed_on)
        e.fault("ESTOP"); e.stop(); e.resume()
        self.assertEqual(e.state,"ERROR")
        with self.assertRaises(ValueError): e.start()
        e.reset(); e.advance(10000)
        self.assertEqual(e.state,"IDLE")

    def test_switch_mode_releases_then_next_click(self):
        e=Engine(Settings(mode="SWITCH", target=1)); e.start()
        e.advance(300,False); e.advance(0,True)
        self.assertEqual(e.state,"HOLD")
        e.advance(3000,True)
        self.assertEqual(e.state,"RUN")
        e.advance(100,False); e.advance(1900,False)
        self.assertFalse(e.feed_on); self.assertTrue(e.crank_on)
        e.advance(0,True); self.assertEqual(e.state,"HOLD")
        e.advance(3000,True)
        self.assertEqual(e.state,"COMPLETE")

    def test_early_click_fault(self):
        e=Engine(Settings(mode="SWITCH")); e.start(True)
        e.advance(3000,True); e.advance(100,False); e.advance(0,True)
        self.assertEqual(e.error,"FEED_WINDOW")
        self.assertFalse(e.feed_on); self.assertFalse(e.crank_on)

    def test_stuck_and_missing_switch(self):
        e=Engine(Settings(mode="SWITCH")); e.start(True)
        e.advance(4000,True)
        self.assertEqual(e.error,"SWITCH_STUCK")
        e.reset(); e.start(False); e.advance(8000,False)
        self.assertEqual(e.error,"LOWER_TIMEOUT")

    def test_invalid_settings(self):
        for kwargs in ({"hold":0},{"feed":0},{"feed":4000},{"target":0},{"delay":float("nan")},{"mode":"HARDWARE"},{"timeout":3000}):
            with self.subTest(kwargs=kwargs), self.assertRaises(ValueError): Settings(**kwargs).validate()

    def test_chunking(self):
        a,b=Engine(),Engine(); a.start(); b.start()
        a.advance(25500)
        for _ in range(2550): b.advance(10)
        self.assertEqual(a.snapshot(),b.snapshot())

    def test_feed_opt_out_keeps_crank_functional(self):
        e=Engine(Settings(mode="SWITCH",feed_enabled=False));e.start(True)
        e.advance(3000,True);e.advance(100,False)
        self.assertTrue(e.crank_on);self.assertFalse(e.feed_on)
        e.advance(0,True)
        self.assertEqual(e.state,"HOLD")

    def test_invalid_speed_percent(self):
        for value in (0,101,1.5,True,float("nan")):
            with self.assertRaises(ValueError):Settings(feed_speed=value).validate()

    def test_invalid_crank_speed_percent(self):
        for value in (0,101,1.5,True,float("nan")):
            with self.assertRaises(ValueError):Settings(crank_speed=value).validate()

    def test_one_point_five_second_feed_runtime(self):
        e=Engine(Settings(mode="SWITCH",feed=1500));e.start(True)
        e.advance(3000,True);e.advance(1000,False)
        self.assertTrue(e.feed_on)
        e.advance(1499,False);self.assertTrue(e.feed_on)
        e.advance(1,False);self.assertFalse(e.feed_on)
        self.assertTrue(e.crank_on)
        self.assertEqual(e.feed_elapsed,1500)


if __name__=="__main__": unittest.main()
