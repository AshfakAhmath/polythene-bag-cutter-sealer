"""Alarm timing and real sketch interlocks with the user's active-LOW module."""
import subprocess
import unittest
from tests.compiler_support import ROOT, COMPILER
from bench.protocol import frame_payload, parse_line


@unittest.skipUnless(COMPILER, 'Native compiler unavailable')
class AlarmBuzzerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.exe=ROOT/'build/native_alarm_sketch.exe'
        cls.unit=ROOT/'build/native_alarm_buzzer.exe'
        for source,exe in (('native_crank_dashboard.cpp',cls.exe),('native_alarm_buzzer.cpp',cls.unit)):
            subprocess.run([COMPILER,'-std=c++11','-static','-Wall','-Wextra',
                            '-I',str(ROOT/'tests/stubs'),str(ROOT/'tests'/source),'-o',str(exe)],
                           check=True,capture_output=True,text=True)

    @staticmethod
    def click(pin):
        return [f'PIN {pin} 0','T 30',f'PIN {pin} 1','T 30']

    @staticmethod
    def rx(text):
        return 'RX '+frame_payload('C,'+text.replace(' ', ',')).strip()

    def execute(self,steps,panel=True):
        text=subprocess.run([str(self.exe)]+(['--panel'] if panel else []),
                            input='\n'.join(steps)+'\n',capture_output=True,text=True,check=True).stdout
        sounds=[int(x.split()[1]) for x in text.splitlines() if x.startswith('BUZZER ')]
        statuses=[parse_line(x) for x in text.splitlines() if x.startswith('@S,')]
        return text,sounds,statuses

    def test_polarity_pattern_priority_rollover_and_pin_isolation(self):
        subprocess.run([str(self.unit)],check=True,capture_output=True,text=True)

    def test_boot_silent_start_beeps_without_delaying_crank_and_reboot_silent(self):
        text,sounds,statuses=self.execute(['T 0']+self.click(3)+['T 70','T 200','REBOOT','T 0'])
        self.assertEqual(sounds,[0,0,1,1,1,0,0,0,0])
        # The start beep is an indication, not a pre-motion countdown.
        ios=[x for x in text.splitlines() if x.startswith('IO ')]
        self.assertEqual(ios[2],'IO 179,0,1,1')
        self.assertEqual(statuses[-1]['state'],'IDLE')
        self.assertIn('VALUES 2000,500,1000,30000,50,100,70,1000,1',text)

    def test_stop_alarm_latches_release_does_not_clear_reset_silences(self):
        steps=self.click(3)+['PIN 4 0','PIN 4 1','T 180','T 180','T 180','T 180','T 180','T 900','REBOOT','T 0']
        text,sounds,statuses=self.execute(steps)
        self.assertEqual(sounds[-10:],[1,1,0,1,0,1,0,1,0,0])
        self.assertEqual([x for x in text.splitlines() if x.startswith('IO ')][-1],'IO 0,0,0,0')
        self.assertTrue(any(x['fault']=='ESTOP_INPUT' for x in statuses))
        self.assertEqual(statuses[-1]['state'],'IDLE')

    def test_faults_alarm_with_both_motors_already_off(self):
        cases={
            'LCD_LINK':(self.click(3)+['LCD OFF','T 500'],True),
            'HOST_TIMEOUT':([self.rx('START 1'),'T 1501'],False),
            'LOWER_TIMEOUT':([self.rx('SET 1 100 0 100 4000 1000 1 SWITCH 1'),self.rx('START 2'),
                              'PIN 8 0','T 50','T 100','T 100','PIN 8 1','T 50','T 1000'],False),
            'ESTOP':([self.rx('ESTOP 1')],False),
            'SWITCH_STUCK':(self.click(3)+['PIN 2 0','T 25','T 30000'],True),
            'POSITION_CHANGED':(self.click(3)+self.click(16)+['PIN 2 0','T 25'],True),
            'UPPER_LOST':(self.click(3)+['PIN 8 0','T 50','PIN 8 1','T 50'],True),
            'UPPER_TIMEOUT':(self.click(3)+['T 30000'],True),
        }
        for fault,(steps,panel) in cases.items():
            with self.subTest(fault=fault):
                text,sounds,statuses=self.execute(steps+['T 0','T 100'],panel)
                self.assertEqual(statuses[-1]['fault'],fault)
                self.assertEqual(sounds[-1],1)
                self.assertEqual([x for x in text.splitlines() if x.startswith('IO ')][-1],'IO 0,0,0,0')
                self.assertEqual([x for x in text.splitlines() if x.startswith('FEEDIO ')][-1],'FEEDIO 0,0,0,0')

    def test_completion_three_beeps_and_motors_stay_off(self):
        steps=[self.rx('SET 1 100 0 100 4000 30000 1 SWITCH 1 50 50 0'),
               self.rx('START 2'),'PIN 8 0','T 50','T 100','T 100','PIN 8 1','T 50',
               'PIN 2 0','T 25','T 100','T 200','T 200','T 200','T 200','T 200']
        text,sounds,statuses=self.execute(steps,False)
        self.assertEqual(sounds[-6:],[1,0,1,0,1,0])
        self.assertEqual(statuses[-1]['state'],'COMPLETE')
        self.assertEqual(statuses[-1]['completed'],1)
        self.assertEqual((statuses[-1]['crank'],statuses[-1]['feed']),(0,0))

    def test_held_upper_release_latches_alarm_and_stops_outputs(self):
        text,sounds,statuses=self.execute(self.click(3)+['PIN 8 0','T 50','PIN 8 1','T 50','T 450','T 200'])
        self.assertEqual(statuses[-1]['state'],'ERROR')
        self.assertEqual(statuses[-1]['fault'],'UPPER_LOST')
        self.assertEqual(statuses[-1]['upper'],0);self.assertEqual(statuses[-1]['upper_latched'],0)
        self.assertEqual((statuses[-1]['crank'],statuses[-1]['feed']),(0,0))
        self.assertEqual(sounds[-3:],[1,1,0]) # Repeating alarm's ON/ON/OFF samples.

    def test_usb_stop_beeps_twice_with_both_commands_off(self):
        text,sounds,statuses=self.execute([self.rx('START 1'),self.rx('STOP 2'),
                                         'T 200','T 200','T 200'],False)
        self.assertEqual(sounds,[1,1,0,1,0])
        self.assertEqual(statuses[-1]['state'],'STOPPED')
        self.assertEqual((statuses[-1]['crank'],statuses[-1]['feed']),(0,0))
