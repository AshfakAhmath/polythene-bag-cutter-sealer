"""Exercise the actual sketch's panel inputs and isolated EEPROM recovery."""
import subprocess
import unittest
from tests.compiler_support import ROOT, COMPILER
from bench.protocol import frame_payload, parse_line


@unittest.skipUnless(COMPILER, 'Native compiler unavailable')
class LocalPanelTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.exe=ROOT/'build/native_local_panel.exe'
        subprocess.run([COMPILER,'-std=c++11','-static','-Wall','-Wextra','-I',str(ROOT/'tests/stubs'),
                        str(ROOT/'tests/native_crank_dashboard.cpp'),'-o',str(cls.exe)],check=True,capture_output=True,text=True)

    @staticmethod
    def click(pin):
        return [f'PIN {pin} 0','T 30',f'PIN {pin} 1','T 30']

    @staticmethod
    def rx(value):
        return 'RX '+frame_payload('C,'+value.replace(' ', ',')).strip()

    def run_panel(self,commands):
        output=subprocess.run([str(self.exe),'--panel'],input='\n'.join(commands)+'\n',
                              check=True,capture_output=True,text=True).stdout
        frames=[parse_line(x) for x in output.splitlines() if x.startswith('@')]
        return output,frames

    def test_boot_stopped_local_defaults_and_explicit_start(self):
        text,frames=self.run_panel(['T 200']+['T 0']*85)
        self.assertTrue(all(x['state']=='IDLE' for x in frames if x['kind']=='STATUS'))
        self.assertIn('PANEL 1,0,0,0,2000,500,50,1',text)
        self.assertIn('LCD HELD IDLE',text)
        text,frames=self.run_panel(self.click(3)+['T 2000'])
        self.assertEqual(frames[-1]['state'],'SEEK')
        self.assertNotIn('HOST_TIMEOUT',text)
        self.assertIn('IO 179,0,1,1',text)

    def test_serial_cannot_take_over_local_job(self):
        text,frames=self.run_panel([self.rx('SET 1 3000 1000 1000 4000 30000 5 SWITCH'),self.rx('START 2')]+self.click(3)+['T 200'])
        self.assertEqual(sum(x.get('value')=='SELECT_USB_ON_LCD' for x in frames),2)
        self.assertEqual(frames[-1]['state'],'SEEK')
        self.assertIn('PANEL 1,0,0,0,2000,500,50,1',text)

    def test_stop_immediate_latched_until_reset_and_no_restart_on_release(self):
        text,frames=self.run_panel(self.click(3)+['PIN 4 0','PIN 4 1','T 200']+self.click(3))
        self.assertEqual(frames[-1]['fault'],'ESTOP_INPUT')
        self.assertEqual([x for x in text.splitlines() if x.startswith('IO ')][-1],'IO 0,0,0,0')
        self.assertEqual([x for x in text.splitlines() if x.startswith('FEEDIO ')][-1],'FEEDIO 0,0,0,0')
        # Open menu, move DOWN to Reset, confirm. Reset doesn't start anything.
        text,frames=self.run_panel(self.click(3)+['PIN 4 0','PIN 4 1']+self.click(16)+self.click(15)*11+self.click(16)+['T 200'])
        self.assertEqual(frames[-1]['state'],'IDLE')
        self.assertEqual(frames[-1]['crank'],0)

    def test_pause_freezes_and_settings_locked_until_stopped(self):
        text,frames=self.run_panel(self.click(3)+self.click(16)+['T 4000']+self.click(14)+self.click(15)+['T 200'])
        self.assertEqual(frames[-1]['state'],'PAUSED')
        self.assertEqual(frames[-1]['crank'],0)
        self.assertIn('PANEL 1,0,0,0,2000,500,50,1',text)
        text,frames=self.run_panel(self.click(3)+self.click(16)+['T 4000']+self.click(16)+['T 200'])
        self.assertEqual(frames[-1]['state'],'SEEK')
        self.assertNotIn('HOST_TIMEOUT',text)

    def test_lcd_disconnect_stops_and_never_falls_back_to_usb(self):
        text,frames=self.run_panel(self.click(3)+['LCD OFF','T 500',self.rx('START 1'),'T 200'])
        self.assertEqual(frames[-1]['fault'],'LCD_LINK')
        self.assertIn('PANEL 1,0,0,0',text)
        self.assertEqual([x for x in text.splitlines() if x.startswith('IO ')][-1],'IO 0,0,0,0')

    def test_edit_save_and_feed_selection_persist(self):
        # The final profile enables feed. An operator can disable it and Save.
        steps=self.click(16)*2+self.click(14)+self.click(16)
        steps+=self.click(15)*8+self.click(16)+self.click(15)+self.click(16)
        steps+=self.click(15)+self.click(16)+['LOAD','T 200']
        text,frames=self.run_panel(steps)
        self.assertIn('SAVED 2100,500,1000,50,0',text)
        self.assertTrue(all(x['crank']==0 for x in frames if x['kind']=='STATUS'))

    def test_explicit_usb_selection_restores_host_watchdog_and_blocks_panel_start(self):
        # UP wraps to Factory defaults, then Control source.
        steps=self.click(16)+self.click(14)*2+self.click(16)+self.click(3)
        steps+=[self.rx('START 1'),'T 1501']
        text,frames=self.run_panel(steps)
        self.assertIn('PANEL 0,0,12,0',text)
        self.assertEqual(frames[-1]['fault'],'HOST_TIMEOUT')

    def test_panel_cycle_feeds_only_at_upper_then_cranks_to_lower_and_counts_hold(self):
        steps=self.click(3)+['PIN 8 0','T 50','T 500','T 1000','PIN 8 1','T 50','PIN 2 0','T 25','T 100','T 1900']
        text,frames=self.run_panel(steps)
        statuses=[x for x in frames if x['kind']=='STATUS']
        self.assertTrue(any(x['state']=='HOLD' and not x['driver'] for x in statuses))
        self.assertTrue(any(x['feed_driver'] and not x['driver'] and x['upper'] for x in statuses))
        self.assertEqual(statuses[-1]['feed_elapsed'],1000)
        self.assertEqual(statuses[-1]['crank'],1)
        self.assertEqual(statuses[-1]['feed'],0)
        self.assertEqual(statuses[-1]['completed'],1)
        self.assertEqual(statuses[-1]['state'],'RAISE')

    def test_held_start_at_boot_requires_release_and_new_press(self):
        result=subprocess.run([str(self.exe),'--panel','--start-held'],input='T 1000\nT 1000\n',
                              check=True,capture_output=True,text=True)
        frames=[parse_line(x) for x in result.stdout.splitlines() if x.startswith('@S,')]
        self.assertTrue(all(x['state']=='IDLE' and not x['crank'] for x in frames))

    def test_button_bounce_produces_one_menu_action(self):
        text,_=self.run_panel(['PIN 16 0','T 5','PIN 16 1','T 5','PIN 16 0','T 30','T 100'])
        self.assertIn('PANEL 1,1,0,0',text)
        self.assertNotIn('PANEL 1,1,0,1',text)

    def test_hold_to_edit_repeats_and_accelerates_large_bag_counts(self):
        steps=self.click(16)+self.click(15)*3+self.click(16)+['PIN 14 0','T 30','T 600','T 2000','T 2000','PIN 14 1','T 30']
        steps+=self.click(16)+['T 200']
        text,frames=self.run_panel(steps)
        self.assertIn('PANEL 1,1,3,0,2000,500,162,1',text)
        self.assertTrue(all(x['crank']==0 for x in frames if x['kind']=='STATUS'))

    def test_every_setting_label_and_value_are_visible_on_two_rows(self):
        labels=['Pasting hold','Upper settle','Feed run time','Target bags','Feed speed','Crank speed',
                'Switch ignore','Switch timeout','Feed enable','Save settings','Load saved','Reset count','Control source','Factory defaults']
        values=['2.0s','0.5s','1.0s','50','100%','70%','1.0s','30.0s','ON','OK save to Uno','OK load from Uno','OK count/fault=0','PANEL OK -> USB','OK then OK reset']
        steps=self.click(16)
        for _ in labels:steps+=['T 200']+['T 0']*70+self.click(15)
        text,_=self.run_panel(steps)
        for label,value in zip(labels,values):
            self.assertIn('LCD '+label,text)
            self.assertIn('LCD '+value,text)
        self.assertTrue(all(len(x[4:])==16 for x in text.splitlines() if x.startswith('LCD ')))

    def test_hardware_reboot_keeps_confirmed_values_manual_preset_and_stays_stopped(self):
        # Save manual preset hold=2.1, auto-confirm 2.2, Start, reset header.
        steps=self.click(16)*2+self.click(14)+self.click(16)
        steps+=self.click(15)*9+self.click(16)+self.click(17)
        steps+=self.click(16)+self.click(14)*9+self.click(16)+self.click(14)+self.click(16)+self.click(17)
        steps+=self.click(3)+['T 200','REBOOT','T 200']+['T 0']*35
        text,frames=self.run_panel(steps)
        statuses=[x for x in frames if x['kind']=='STATUS']
        self.assertTrue(any(x['state']=='SEEK' for x in statuses))
        self.assertEqual(statuses[-1]['state'],'IDLE')
        self.assertEqual(statuses[-1]['completed'],0)
        self.assertIn('PANEL 1,0,0,0,2200,500,50,1',text)
        self.assertIn('VALUES 2200,500,1000,30000,50,100,70,1000,1',text)
        self.assertEqual([x for x in text.splitlines() if x.startswith('IO ')][-1],'IO 0,0,0,0')
        self.assertEqual([x for x in text.splitlines() if x.startswith('FEEDIO ')][-1],'FEEDIO 0,0,0,0')

        # The manual preset is independent, and explicit Load also survives reset.
        text,frames=self.run_panel(steps+['LOAD']+self.click(16)+self.click(15)*10+self.click(16)+['T 200','REBOOT','T 200'])
        self.assertIn('SAVED 2100,500,1000,50,1',text)
        self.assertIn('VALUES 2100,500,1000,30000,50,100,70,1000,1',text)
        self.assertEqual(frames[-1]['state'],'IDLE')
        self.assertEqual(frames[-1]['crank'],0)

    def test_reset_keeps_every_confirmed_value(self):
        steps=self.click(16)
        # Change/confirm every field, then reboot. Autosave covers all fields.
        for index in range(9):
            steps+=self.click(16)+self.click(15 if index in (4,6,8) else 14)+self.click(16)+self.click(15)
        steps+=['REBOOT','T 200']
        text,frames=self.run_panel(steps)
        values=[x for x in text.splitlines() if x.startswith('VALUES ')]
        self.assertIn('VALUES 2100,600,1100,31000,51,99,71,900,0',values)
        self.assertEqual(values[-1],'VALUES 2100,600,1100,31000,51,99,71,900,0')
        self.assertEqual(frames[-1]['state'],'IDLE')
        self.assertEqual((frames[-1]['completed'],frames[-1]['crank'],frames[-1]['feed']),(0,0,0))

    def test_load_without_saved_preset_keeps_current_edits(self):
        steps=self.click(16)*2+self.click(14)+self.click(16)
        steps+=self.click(15)*10+self.click(16)+['T 200']+['T 0']*70
        text,frames=self.run_panel(steps)
        self.assertIn('LCD No saved preset',text)
        self.assertIn('PANEL 1,1,10,0,2100,500,50,1',text)
        self.assertEqual(frames[-1]['state'],'IDLE')

    def test_back_confirms_value_without_separate_save_and_reset_keeps_it(self):
        steps=self.click(16)*2+self.click(14)+self.click(17)+['REBOOT','T 200']
        text,frames=self.run_panel(steps)
        self.assertEqual([x for x in text.splitlines() if x.startswith('VALUES ')][-1],
                         'VALUES 2100,500,1000,30000,50,100,70,1000,1')
        self.assertEqual(frames[-1]['state'],'IDLE')

    def test_reset_mid_edit_uses_previous_confirmed_value(self):
        steps=self.click(16)*2+self.click(14)+self.click(16)
        steps+=self.click(16)+self.click(14)+['REBOOT','T 200']
        text,frames=self.run_panel(steps)
        self.assertEqual([x for x in text.splitlines() if x.startswith('VALUES ')][-1],
                         'VALUES 2100,500,1000,30000,50,100,70,1000,1')
        self.assertEqual(frames[-1]['state'],'IDLE')

    def test_factory_defaults_needs_two_presses_and_persists_without_start(self):
        steps=self.click(16)*2+self.click(14)+self.click(16)+self.click(17)
        steps+=self.click(16)+self.click(14)+self.click(16)
        before,_=self.run_panel(steps)
        self.assertEqual([x for x in before.splitlines() if x.startswith('VALUES ')][-1],
                         'VALUES 2100,500,1000,30000,50,100,70,1000,1')
        text,frames=self.run_panel(steps+self.click(16)+['REBOOT','T 200'])
        self.assertEqual([x for x in text.splitlines() if x.startswith('VALUES ')][-1],
                         'VALUES 2000,500,1000,30000,50,100,70,1000,1')
        self.assertTrue(all(not x['crank'] and not x['feed'] for x in frames if x['kind']=='STATUS'))

    def test_factory_confirmation_timeout_cancel_and_fault_block(self):
        edit=self.click(16)*2+self.click(14)+self.click(16)+self.click(17)
        factory=self.click(16)+self.click(14)+self.click(16)
        variants=[factory+['T 5000']+self.click(16),
                  factory+self.click(17)+self.click(16)+self.click(16),
                  ['PIN 4 0','PIN 4 1']+self.click(16)+self.click(14)+self.click(16)*2]
        for steps in variants:
            text,frames=self.run_panel(edit+steps+['T 200'])
            self.assertEqual([x for x in text.splitlines() if x.startswith('VALUES ')][-1],
                             'VALUES 2100,500,1000,30000,50,100,70,1000,1')
            self.assertTrue(all(not x['crank'] and not x['feed'] for x in frames if x['kind']=='STATUS'))

    def test_legacy_manual_preset_used_on_first_upgrade_without_motion(self):
        output=subprocess.run([str(self.exe),'--panel','--legacy-preset'],
                              input='T 200\nREBOOT\nT 200\n',check=True,capture_output=True,text=True).stdout
        self.assertEqual([x for x in output.splitlines() if x.startswith('VALUES ')][-1],
                         'VALUES 2300,500,1000,30000,50,100,70,1000,1')
        statuses=[parse_line(x) for x in output.splitlines() if x.startswith('@S,')]
        self.assertTrue(all(x['state']=='IDLE' and not x['crank'] and not x['feed'] for x in statuses))

    def test_eeprom_only_writes_on_confirmation_and_not_during_motion(self):
        edit=self.click(16)*2+['PIN 14 0','T 30','T 600','T 2000','PIN 14 1','T 30']
        output,_=self.run_panel(edit)
        counts=[int(x.split()[1]) for x in output.splitlines() if x.startswith('EEPROM_WRITES ')]
        self.assertEqual(len(set(counts)),1)
        self.assertGreater(counts[0],0) # One-time stopped settings migration already committed.
        end=self.click(16)+self.click(17)
        output,_=self.run_panel(edit+end)
        written=[int(x.split()[1]) for x in output.splitlines() if x.startswith('EEPROM_WRITES ')][-1]
        self.assertGreater(written,0)
        output,frames=self.run_panel(edit+end+self.click(3)+['T 500','T 500']+self.click(16)+['T 1000'])
        counts=[int(x.split()[1]) for x in output.splitlines() if x.startswith('EEPROM_WRITES ')]
        self.assertEqual(counts[-1],written)
        self.assertEqual(frames[-1]['state'],'PAUSED')

    def test_fault_reset_keeps_auto_saved_values_and_clears_alarm_without_restart(self):
        steps=self.click(16)*2+self.click(14)+self.click(16)+self.click(17)
        steps+=self.click(3)+['PIN 4 0','PIN 4 1','T 200','REBOOT','T 200']
        text,frames=self.run_panel(steps)
        self.assertTrue(any(x.get('fault')=='ESTOP_INPUT' for x in frames))
        self.assertEqual(frames[-1]['state'],'IDLE')
        self.assertEqual(frames[-1]['completed'],0)
        self.assertEqual([x for x in text.splitlines() if x.startswith('VALUES ')][-1],
                         'VALUES 2100,500,1000,30000,50,100,70,1000,1')
        self.assertEqual([x for x in text.splitlines() if x.startswith('BUZZER ')][-1],'BUZZER 0')

    def test_explicit_load_blocked_in_usb_mode_and_fault(self):
        steps=self.click(16)+self.click(14)*2+self.click(16)
        steps+=self.click(16)+self.click(14)*2+self.click(16)+['T 200']+['T 0']*70
        text,frames=self.run_panel(steps)
        self.assertIn('LCD Select PANEL',text)
        self.assertEqual(frames[-1]['state'],'IDLE')
        steps=['PIN 4 0','PIN 4 1']+self.click(16)+self.click(15)*10+self.click(16)
        text,frames=self.run_panel(steps+['T 200']+['T 0']*70)
        # The final firmware suppresses transient notices during faults. The
        # selection stays on Load saved and must not clear/start or write data.
        self.assertIn('LCD Load saved',text)
        writes=[int(x.split()[1]) for x in text.splitlines() if x.startswith('EEPROM_WRITES ')]
        self.assertEqual(len(set(writes)),1)
        self.assertEqual(frames[-1]['fault'],'ESTOP_INPUT')

    def test_manual_pause_at_700ms_retains_only_300ms_remaining(self):
        # This tests manual PAUSE only: there is no 24V-loss sensor input yet.
        steps=self.click(3)+['PIN 8 0','T 50','T 500','T 670']
        steps+=self.click(16)+['T 5000']+self.click(16)+['T 270','T 200']
        text,frames=self.run_panel(steps)
        paused=[x for x in frames if x.get('state')=='PAUSED']
        self.assertTrue(paused)
        self.assertTrue(all(x['feed_elapsed']==700 and not x['crank'] and not x['feed'] for x in paused))
        self.assertEqual(frames[-1]['feed_elapsed'],1000)
        self.assertEqual((frames[-1]['state'],frames[-1]['crank'],frames[-1]['feed']),('RUN',1,0))

    def test_lower_click_release_during_paused_hold_keeps_timer_and_count(self):
        steps=self.click(3)+['PIN 8 0','T 50','T 500','T 1000','PIN 8 1','T 50',
                              'PIN 2 0','T 25','T 100']+self.click(16)
        steps+=['PIN 2 1','T 25','T 5000','PIN 2 0','T 25','PIN 2 1','T 25']
        steps+=self.click(16)+['T 1839','T 1','T 100']
        text,frames=self.run_panel(steps)
        paused=[x for x in frames if x.get('state')=='PAUSED']
        self.assertTrue(paused)
        self.assertTrue(all(x['elapsed']==130 and x['completed']==0 and not x['crank'] and not x['feed'] for x in paused))
        self.assertEqual(frames[-1]['fault'],'NONE');self.assertEqual(frames[-1]['completed'],1)
        self.assertEqual(frames[-1]['state'],'RAISE')


@unittest.skipUnless(COMPILER, 'Native compiler unavailable')
class PanelPersistenceTests(unittest.TestCase):
    def test_crc_and_every_interrupted_write_keep_previous_settings(self):
        exe=ROOT/'build/native_panel_settings.exe'
        subprocess.run([COMPILER,'-std=c++11','-static','-Wall','-Wextra','-I',str(ROOT/'tests/stubs'),
                        str(ROOT/'tests/native_panel_settings.cpp'),'-o',str(exe)],check=True,capture_output=True,text=True)
        subprocess.run([str(exe)],check=True,capture_output=True,text=True)
