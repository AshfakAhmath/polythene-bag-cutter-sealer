"""Motor output/timing checks of the held-upper sketch, entirely offline."""
import subprocess
import unittest
from tests.compiler_support import ROOT,COMPILER
from tests.firmware_support import FirmwareBoard


@unittest.skipUnless(COMPILER,'Native compiler unavailable')
class CrankDashboardFirmwareTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.board=FirmwareBoard(ROOT/'build/native_upper_hold.exe')
        subprocess.run([COMPILER,'-std=c++11','-static','-Wall','-Wextra','-I',str(ROOT/'tests/stubs'),
                        str(ROOT/'tests/native_crank_dashboard.cpp'),'-o',str(cls.board.exe)],check=True,capture_output=True,text=True)

    def execute(self,steps,panel=False):return self.board.execute(steps,panel)

    def test_upper_arrival_held_through_inhibition_is_not_lost(self):
        steps=['RX SET 1 200 100 200 4000 1000 2 SWITCH 1 50 50 100','RX START 2',
               'PIN 8 0','T 49','PIN 2 0','T 1','PIN 2 1','T 25']
        _,s=self.execute(steps)
        self.assertEqual((s[-1]['state'],s[-1]['upper'],s[-1]['crank']),('OPEN',1,0))
        _,s=self.execute(steps+['T 100'])
        self.assertEqual((s[-1]['state'],s[-1]['feed'],s[-1]['crank']),('FEED',1,0))

    def test_short_raw_upper_loss_stops_feed_immediately_and_preserves_time(self):
        steps=self.board.home()+['T 50','PIN 8 1','T 1','PIN 8 0','T 24']
        _,s=self.execute(steps)
        self.assertEqual((s[-1]['state'],s[-1]['feed'],s[-1]['feed_elapsed'],s[-1]['fault']),('FEED',0,50,'NONE'))
        _,s=self.execute(steps+['T 1','T 150'])
        self.assertEqual((s[-1]['state'],s[-1]['feed_elapsed'],s[-1]['crank']),('RUN',200,1))

    def test_qualified_upper_loss_latches_fault_and_never_auto_restarts(self):
        steps=self.board.home()+['PIN 8 1','T 50']
        _,s=self.execute(steps)
        self.assertEqual((s[-1]['fault'],s[-1]['feed'],s[-1]['crank']),('UPPER_LOST',0,0))
        _,s=self.execute(steps+['PIN 8 0','T 50'])
        self.assertEqual((s[-1]['fault'],s[-1]['feed'],s[-1]['crank']),('UPPER_LOST',0,0))

    def test_upper_must_remain_held_during_settle_and_top_pause(self):
        _,s=self.execute(self.board.home()[:-1]+['PIN 8 1','T 50'])
        self.assertEqual(s[-1]['fault'],'UPPER_LOST')
        _,s=self.execute(self.board.home()+['RX PAUSE 3','PIN 8 1','T 50'])
        self.assertEqual(s[-1]['fault'],'UPPER_LOST')

    def test_starting_with_upper_already_pressed_needs_release_and_fresh_contact(self):
        steps=['PIN 8 0','T 50','RX START 1','T 100']
        _,s=self.execute(steps)
        self.assertEqual((s[-1]['state'],s[-1]['feed']),('SEEK',0))
        _,s=self.execute(steps+['PIN 8 1','T 50','PIN 8 0','T 50'])
        self.assertEqual((s[-1]['state'],s[-1]['crank']),('OPEN',0))

    def test_stop_and_persistent_lower_interlocks_remain(self):
        _,s=self.execute(self.board.home()+['PIN 4 0'])
        self.assertEqual((s[-1]['fault'],s[-1]['feed'],s[-1]['crank']),('ESTOP_INPUT',0,0))
        _,s=self.execute(self.board.home()+['PIN 2 0','T 1000'])
        self.assertEqual((s[-1]['fault'],s[-1]['feed'],s[-1]['crank']),('SWITCH_STUCK',0,0))

    def test_ten_held_cycles_with_blocked_arrivals_have_no_missed_top_or_extra_count(self):
        steps=self.board.home(target=10)
        for i in range(10):
            steps += [f'RX PING {100+i}','T 200','PIN 8 1','T 50',
                      'PIN 2 0','T 25','PIN 2 1','T 25','T 175']
            if i<9:
                steps += ['PIN 8 0','T 49','PIN 2 0','T 1','PIN 2 1','T 25','T 100']
        _,s=self.execute(steps)
        self.assertEqual((s[-1]['state'],s[-1]['completed'],s[-1]['fault']),('COMPLETE',10,'NONE'))
        self.assertTrue(all(not(x['feed'] and x['crank']) for x in s))
        self.assertTrue(all(x['upper'] and x['raw_upper'] for x in s if x['feed']))

    def test_panel_mode_identifies_held_variant_and_retains_saved_settings(self):
        steps=['PIN 16 0','T 30','PIN 16 1','T 30',
               'PIN 16 0','T 30','PIN 16 1','T 30',
               'PIN 14 0','T 30','PIN 14 1','T 30',
               'PIN 16 0','T 30','PIN 16 1','T 30','REBOOT','T 200']+['T 1']*40
        text,s=self.execute(steps,panel=True)
        self.assertEqual(s[-1]['state'],'IDLE')
        self.assertIn('VALUES 2100,500,1000,30000,50,100,70,1000,1',text)
        self.assertIn('LCD HELD IDLE',text)

    def test_sequence_faults_show_the_triggering_phase_and_frozen_input_sample(self):
        # Local settings: 2s hold, .5s settle, 1s feed. No host motion commands.
        seek=['PIN 3 0','T 30','PIN 3 1','T 30','PIN 8 0','T 50','T 500','T 1000']
        down=seek+['PIN 8 1','T 50']
        hold=down+['PIN 2 0','T 25','PIN 2 1','T 25']
        raising=hold+['T 1975','T 1001']
        cases=[(down+['T 1450','PIN 8 0','T 50'],'UPPER ON DOWN','U1 L0 raw U1L0'),
               (hold+['PIN 8 0','T 50'],'UPPER IN HOLD','U1 L0 raw U1L0'),
               (raising+['PIN 2 0','T 25'],'LOWER ON UP','U0 L1 raw U0L1')]
        for steps,label,inputs in cases:
            with self.subTest(label=label):
                # Release all contacts after fault. LCD must preserve the
                # fault-time sample while telemetry may show live release.
                text,s=self.execute(steps+['PIN 2 1','PIN 8 1','T 50','T 200']+['T 1']*70,panel=True)
                self.assertEqual((s[-1]['fault'],s[-1]['feed'],s[-1]['crank']),('SWITCH_SEQUENCE',0,0))
                self.assertIn('LCD '+label,text);self.assertIn('LCD '+inputs,text)
                self.assertEqual((s[-1]['upper'],s[-1]['lower']),(0,0))

    def test_twenty_five_cycles_and_next_valid_upper_have_no_sequence_fault(self):
        steps=self.board.home(target=50)
        for i in range(25):
            steps += [f'RX PING {100+i}','T 200','PIN 8 1','T 50','PIN 2 0','T 25','PIN 2 1','T 25','T 175']
            if i<24:steps+=['PIN 8 0','T 50','T 100']
        _,s=self.execute(steps+['PIN 8 0','T 50'])
        self.assertEqual((s[-1]['state'],s[-1]['completed'],s[-1]['fault']),('OPEN',25,'NONE'))

    def departure(self):
        # Real default settle/feed exhaust the old top-click window well before
        # descent starts. Keep the USB watchdog supplied; no board is connected.
        return self.board.home(feed=1000,delay=500,timeout=5000)+['RX PING 3','T 1000','RX PING 4']

    def test_early_upper_recontact_after_default_feed_does_not_fault_or_reopen_feed(self):
        steps=self.departure()+['PIN 8 1','T 50','PIN 8 0','T 50','PIN 8 1','T 50']
        _,s=self.execute(steps)
        self.assertEqual((s[-1]['state'],s[-1]['fault'],s[-1]['ignored_switch']),('RUN','NONE',1))
        self.assertEqual((s[-1]['feed'],s[-1]['feed_elapsed'],s[-1]['completed']),(0,1000,0))

    def test_departure_guard_has_fixed_1499_1500_boundary(self):
        for wait,expected in [(1399,'NONE'),(1400,'SWITCH_SEQUENCE')]:
            with self.subTest(wait=wait):
                _,s=self.execute(self.departure()+['PIN 8 1','T 50',f'T {wait}','PIN 8 0','T 50'])
                self.assertEqual(s[-1]['fault'],expected)
                self.assertFalse(s[-1]['feed'])

    def test_departure_guard_also_applies_when_feed_is_disabled(self):
        steps=self.board.home(delay=500,enabled=0)+['PIN 8 1','T 50','PIN 8 0','T 50']
        _,s=self.execute(steps)
        self.assertEqual((s[-1]['state'],s[-1]['fault'],s[-1]['ignored_switch']),('RUN','NONE',1))
        self.assertFalse(any(x['feed'] for x in s))

    def test_recontact_one_second_after_departure_is_ignored_without_feeding(self):
        steps=self.departure()+['PIN 8 1','T 50','T 900','PIN 8 0','T 50']
        _,s=self.execute(steps)
        self.assertEqual((s[-1]['state'],s[-1]['fault'],s[-1]['ignored_switch']),('RUN','NONE',1))
        self.assertEqual((s[-1]['feed'],s[-1]['completed']),(0,0))

    def test_departure_repeats_never_extend_the_window(self):
        steps=self.departure()+['PIN 8 1','T 50','PIN 8 0','T 50',
                                'PIN 8 1','T 50','PIN 8 0','T 50',
                                'PIN 8 1','T 50','T 1200','PIN 8 0','T 50']
        _,s=self.execute(steps)
        self.assertEqual((s[-1]['fault'],s[-1]['ignored_switch']),('SWITCH_SEQUENCE',2))

    def test_departure_guard_does_not_hide_upper_at_lower_hold_or_stuck_upper(self):
        steps=self.board.home()+['T 200','PIN 8 1','T 50','PIN 2 0','T 25',
                                'PIN 2 1','T 25','PIN 8 0','T 50']
        _,s=self.execute(steps)
        self.assertEqual((s[-1]['fault'],s[-1]['feed'],s[-1]['crank']),('SWITCH_SEQUENCE',0,0))
        _,s=self.execute(self.board.home()+['T 200','T 1000'])
        self.assertEqual((s[-1]['fault'],s[-1]['feed'],s[-1]['crank']),('UPPER_STUCK',0,0))

    def test_fifty_cycles_with_early_departure_recontacts_count_exactly_once(self):
        steps=self.board.home(target=50)
        for i in range(50):
            steps += [f'RX PING {100+i}','T 200','PIN 8 1','T 50','PIN 8 0','T 50',
                      'PIN 8 1','T 50','PIN 2 0','T 25','PIN 2 1','T 25','T 175']
            if i<49:steps+=['PIN 8 0','T 50','T 100']
        _,s=self.execute(steps)
        self.assertEqual((s[-1]['state'],s[-1]['completed'],s[-1]['fault']),('COMPLETE',50,'NONE'))
        self.assertEqual(s[-1]['ignored_switch'],50)
        self.assertTrue(all(not x['feed'] for x in s if x['state'] in ('RUN','HOLD','RAISE')))

    def raising_with_one_second_lower_guard(self):
        steps=self.board.home(timeout=5000)
        steps[0]=steps[0].rsplit(' ',1)[0]+' 1000'
        return steps+['T 200','PIN 8 1','T 50','PIN 2 0','T 25',
                      'PIN 2 1','T 25','T 175','RX PING 3']

    def test_lower_repeat_boundary_is_fixed_999_1000ms(self):
        for wait,expected in [(974,'NONE'),(975,'SWITCH_SEQUENCE')]:
            with self.subTest(wait=wait):
                _,s=self.execute(self.raising_with_one_second_lower_guard()+[f'T {wait}','PIN 2 0','T 25'])
                self.assertEqual(s[-1]['fault'],expected)
                self.assertEqual(s[-1]['completed'],1);self.assertFalse(s[-1]['feed'])

    def test_lower_repeats_do_not_extend_guard_or_add_counts(self):
        steps=self.raising_with_one_second_lower_guard()+['T 600','PIN 2 0','T 25',
                'PIN 2 1','T 25','T 325','PIN 2 0','T 25']
        _,s=self.execute(steps)
        self.assertEqual((s[-1]['fault'],s[-1]['completed'],s[-1]['ignored_switch']),('SWITCH_SEQUENCE',1,1))

    def test_saved_lower_guard_upgrade_preserves_other_settings_across_interrupted_writes(self):
        exe=ROOT/'build/native_lower_guard_upgrade.exe'
        subprocess.run([COMPILER,'-std=c++11','-static','-Wall','-Wextra','-I',str(ROOT/'tests/stubs'),
                        str(ROOT/'tests/native_lower_guard_upgrade.cpp'),'-o',str(exe)],check=True,capture_output=True,text=True)
        subprocess.run([str(exe)],check=True,capture_output=True,text=True)
