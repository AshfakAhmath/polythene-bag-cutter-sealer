import math
import unittest
from bench.engine import Settings
from bench.view import animation_rotation_ms,motion_angle,upper_motion_angle


class AnimationTimingTests(unittest.TestCase):
    def test_upper_sequence_stays_open_during_feed_and_splits_two_strokes(self):
        self.assertEqual(upper_motion_angle('OPEN',500,2400),0)
        self.assertEqual(upper_motion_angle('FEED',1500,2400),0)
        self.assertEqual(upper_motion_angle('RUN',1200,2400),math.pi)
        self.assertEqual(upper_motion_angle('RAISE',1200,2400),math.tau)
        self.assertEqual(upper_motion_angle('HOLD',1000,2400),math.pi)
    def test_reported_cycle_splits_into_hold_and_movement(self):
        settings=Settings(hold=2000,revolution=2400,crank_speed=70)
        rotation=animation_rotation_ms(settings)
        self.assertEqual(rotation,2400)
        self.assertEqual(settings.hold+rotation,4400)
        self.assertAlmostEqual(motion_angle('RUN',1200,rotation),math.tau)
        self.assertAlmostEqual(motion_angle('RUN',2400,rotation),3*math.pi)

    def test_visual_speed_scaling_and_no_second_rotation_before_real_switch(self):
        settings=Settings(revolution=2400,crank_speed=70)
        self.assertEqual(animation_rotation_ms(settings,100),1680)
        self.assertEqual(animation_rotation_ms(settings,50),3360)
        self.assertEqual(motion_angle('RUN',2700,2400),motion_angle('RUN',2400,2400))
        self.assertEqual(motion_angle('HOLD',1000,2400),math.pi)
