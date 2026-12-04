import tkinter as tk
import unittest
from unittest.mock import patch
from bench.dashboard import Dashboard


class WindowTests(unittest.TestCase):
    def test_main_held_upper_feed_shows_hold_required_and_stored_reference(self):
        root=tk.Tk();app=Dashboard(root);root.after_cancel(app.timer);app.timer=None
        try:
            app.source.set('Arduino USB');app.uno.profile='PARALLEL_BENCH';app.uno.ready=True
            app.uno.upper_supported=app.uno.upper_latch_supported=True
            app.uno.feed_speed_supported=app.uno.crank_speed_supported=app.uno.switch_guard_supported=True
            app.uno.status={'state':'FEED','feed':1,'crank':0,'upper':1,'raw_upper':1,'lower':0,'upper_control':1,'upper_latch_control':1,'upper_latched':1,'feed_elapsed':700}
            app.render()
            self.assertIn('keep upper switch held',app.feed_hint['text'])
            self.assertIn('Top ref: 1',app.count_label['text'])
            self.assertIn('must stay held',app.message_label['text'])
            self.assertEqual(str(app.buttons['START']['state']),'disabled')
        finally:app.close()

    def test_upper_feed_phase_locks_settings_and_shows_correct_sequence(self):
        root=tk.Tk();app=Dashboard(root);root.after_cancel(app.timer);app.timer=None
        try:
            app.source.set('Arduino USB');app.uno.profile='PARALLEL_BENCH';app.uno.ready=True
            app.uno.upper_supported=app.uno.feed_speed_supported=app.uno.crank_speed_supported=app.uno.switch_guard_supported=True
            app.uno.status={'state':'FEED','feed':1,'crank':0,'upper':1,'raw_upper':1,'lower':0,'upper_control':1,'feed_elapsed':700}
            app.render()
            self.assertEqual(str(app.buttons['START']['state']),'disabled')
            self.assertEqual(str(app.buttons['PAUSE']['state']),'normal')
            self.assertEqual(str(app.inputs[0]['state']),'disabled')
            self.assertEqual(str(app.preview_button['state']),'disabled')
            self.assertEqual(app.field_titles['delay']['text'],'Upper settle (s)')
            self.assertIn('Crank OFF',app.message_label['text'])
        finally:app.close()

    def test_factory_defaults_and_feed_choice_survive_connection(self):
        root=tk.Tk()
        with patch('pathlib.Path.read_text',side_effect=FileNotFoundError):
            app=Dashboard(root)
        root.after_cancel(app.timer);app.timer=None
        try:
            s=app.read_settings()
            self.assertEqual((s.hold,s.delay,s.feed,s.target,s.feed_speed,s.crank_speed,s.switch_guard),
                             (2000,500,1000,50,100,70,1000))
            self.assertEqual(s.mode,'SWITCH');self.assertTrue(s.feed_enabled)
            self.assertEqual(app.engine.settings,s)
            self.assertIsNone(app.uno.worker);self.assertEqual(app.engine.state,'IDLE')
            app.variables['timeout'].set('45');app.feed_enabled.set(False)
            app.source.set('Arduino USB');app.uno.profile='PARALLEL_BENCH';app.uno.ready=True
            app.uno.feed_speed_supported=app.uno.crank_speed_supported=True
            app.render()
            self.assertFalse(app.feed_enabled.get())
            self.assertEqual(app.read_settings().timeout,45000)
            self.assertEqual(app.crank_speed.get(),'70');self.assertEqual(app.feed_speed.get(),'100')
        finally:app.close()

    def test_repeat_ignore_setting_capability_validation_and_running_lock(self):
        root=tk.Tk();app=Dashboard(root)
        root.after_cancel(app.timer);app.timer=None
        try:
            app.variables['switch_guard'].set('0.5')
            self.assertEqual(app.read_settings(mode_override='SWITCH').switch_guard,500)
            app.variables['switch_guard'].set('1.1')
            with self.assertRaises(ValueError):app.read_settings(mode_override='SWITCH')
            app.variables['switch_guard'].set('0.5')
            app.source.set('Arduino USB');app.uno.profile='PARALLEL_BENCH';app.uno.ready=True;app.render()
            self.assertEqual(str(app.guard_input['state']),'disabled')
            app.uno.switch_guard_supported=True;app.render()
            self.assertEqual(str(app.guard_input['state']),'normal')
            app.uno.status={'state':'RUN','crank':1,'feed':0,'ignored_switch':2};app.render()
            self.assertEqual(str(app.guard_input['state']),'disabled')
            self.assertIn('Ignored clicks: 2',app.count_label['text'])
        finally:app.close()

    def test_checked_link_details_and_disconnected_banner(self):
        root=tk.Tk();app=Dashboard(root)
        root.after_cancel(app.timer);app.timer=None
        try:
            app.source.set('Arduino USB');app.render()
            self.assertIn('ARDUINO NOT CONNECTED',app.output_banner['text'])
            app.uno.profile='PARALLEL_BENCH';app.uno.checked_transport=True
            app.uno.ready=True;app.uno.feed_speed_supported=True;app.uno.crank_speed_supported=True
            app.uno.damaged_total=2;app.uno.message=app.uno.ready_message();app.render()
            self.assertIn('checked USB 38400',app.connection_label['text'])
            self.assertIn('recovered packets: 2',app.connection_label['text'])
            self.assertEqual(str(app.buttons['START']['state']),'normal')
            self.assertTrue(app.feed_enabled.get())
        finally:app.close()

    def test_timing_preview_reads_speeds_without_commands_or_main_state_changes(self):
        root=tk.Tk();app=Dashboard(root)
        root.after_cancel(app.timer);app.timer=None
        try:
            app.variables["hold"].set("2");app.variables["delay"].set("0.6")
            app.variables["feed"].set("0.8");app.crank_speed.set("80")
            before=app.engine.snapshot()
            app.open_preview();root.update_idletasks()
            preview=app.preview_window
            preview.window.after_cancel(preview.timer);preview.timer=None
            self.assertEqual(preview.playback.settings.revolution,2100)
            self.assertEqual(preview.playback.settings.crank_speed,80)
            self.assertIn("Fits",preview.result["text"])
            controls=preview.message.master
            for width,height in ((1000,820),(800,560)):
                preview.window.geometry(f"{width}x{height}");root.update()
                self.assertLessEqual(controls.winfo_y()+controls.winfo_height(),controls.master.winfo_height())
                for widget in controls.winfo_children():
                    self.assertTrue(widget.winfo_ismapped())
                    self.assertLessEqual(widget.winfo_x()+widget.winfo_width(),controls.winfo_width())
            preview.playback.advance(3000);preview.draw()
            self.assertTrue(preview.playback.engine.feed_on)
            self.assertEqual(app.engine.snapshot(),before)
            self.assertIsNone(app.uno.worker)
            app.crank_speed.set("50");preview.start()
            self.assertEqual(preview.playback.settings.revolution,3360)
            preview.variables["rotation"].set("nan");preview.start()
            self.assertIn("finite",preview.message["text"])
            self.assertFalse(preview.playback.engine.crank_on)
            self.assertFalse(preview.playback.engine.feed_on)
            preview.close();app.open_preview()
            self.assertTrue(app.preview_window.window.winfo_exists())
        finally:app.close()

    def test_crank_speed_independent_input_and_running_lock(self):
        root=tk.Tk();app=Dashboard(root)
        root.after_cancel(app.timer);app.timer=None
        try:
            app.source.set("Arduino USB");app.uno.profile="PARALLEL_BENCH";app.uno.ready=True
            app.uno.feed_speed_supported=True;app.uno.crank_speed_supported=True
            app.render()
            self.assertTrue(app.feed_enabled.get())
            self.assertEqual(str(app.crank_speed_input["state"]),"normal")
            app.crank_speed.set("75");self.assertEqual(app.read_settings().crank_speed,75)
            app.crank_speed.set("101")
            with self.assertRaises(ValueError):app.read_settings()
            app.crank_speed.set("75")
            app.uno.status={"state":"RUN","crank":1,"feed":0,"crank_speed":75}
            app.render();self.assertEqual(str(app.crank_speed_input["state"]),"disabled")
            self.assertIn("Crank: 75%",app.count_label["text"])
        finally:app.close()

    def test_speed_control_validation_and_running_lock(self):
        root=tk.Tk();app=Dashboard(root)
        root.after_cancel(app.timer);app.timer=None
        try:
            app.source.set("Arduino USB");app.uno.profile="PARALLEL_BENCH";app.uno.ready=True;app.uno.feed_speed_supported=True
            app.render();app.feed_enabled.set(True);app.render()
            self.assertEqual(str(app.speed_input["state"]),"normal")
            app.feed_speed.set("75")
            self.assertEqual(app.read_settings().feed_speed,75)
            app.feed_speed.set("101")
            with self.assertRaises(ValueError):app.read_settings()
            app.feed_speed.set("75")
            app.uno.status={"state":"RUN","crank":1,"feed":1,"feed_enabled":1,"feed_speed":75}
            app.render()
            self.assertEqual(str(app.speed_input["state"]),"disabled")
            self.assertIn("75%",app.count_label["text"])
        finally:app.close()

    def test_dual_profile_operator_feed_choice_and_advanced_controls(self):
        root=tk.Tk();app=Dashboard(root)
        root.after_cancel(app.timer);app.timer=None
        try:
            app.source.set("Arduino USB");app.uno.profile="PARALLEL_BENCH";app.uno.ready=True
            app.feed_enabled.set(False);app.render();root.update_idletasks()
            self.assertFalse(app.feed_enabled.get())
            self.assertEqual(str(app.feed_enable_check["state"]),"normal")
            self.assertEqual(str(app.inputs[1]["state"]),"disabled")
            app.feed_enabled.set(True);app.render()
            self.assertEqual(str(app.inputs[1]["state"]),"normal")
            self.assertEqual(str(app.inputs[2]["state"]),"normal")
            self.assertFalse(app.advanced_frame.winfo_ismapped())
            app.toggle_advanced();root.update_idletasks()
            self.assertTrue(app.advanced_frame.winfo_ismapped())
            self.assertFalse(app.field_frames["revolution"].winfo_ismapped())
            app.toggle_advanced();self.assertFalse(app.advanced_frame.winfo_ismapped())
        finally:app.close()

    def test_crank_firmware_profile_sets_switch_mode_and_disables_feed_inputs(self):
        root=tk.Tk();app=Dashboard(root)
        root.after_cancel(app.timer);app.timer=None
        try:
            app.source.set("Arduino USB");app.uno.profile="CRANK_BENCH";app.uno.ready=True
            app.render();root.update_idletasks()
            self.assertEqual(app.sensor_mode.get(),"SWITCH")
            self.assertEqual(float(app.variables["timeout"].get()),30)
            self.assertEqual(str(app.mode_box["state"]),"disabled")
            for index in (1,2,3):self.assertEqual(str(app.inputs[index]["state"]),"disabled")
            self.assertIn("REAL CRANK MOTOR",app.output_banner["text"])
            self.assertIn("Feed not connected",app.count_label["text"])
        finally:app.close()

    def test_small_windows_keep_commands_and_bottom_content_reachable(self):
        root=tk.Tk();app=Dashboard(root)
        # Layout checks do not need animation ticks during synchronous update().
        root.after_cancel(app.timer);app.timer=None
        try:
            for width,height in ((1000,650),(800,560)):
                root.geometry(f"{width}x{height}");root.update()
                for button in app.buttons.values():
                    self.assertTrue(button.winfo_viewable())
                    self.assertGreaterEqual(button.winfo_rootx(),root.winfo_rootx())
                    self.assertLessEqual(button.winfo_rootx()+button.winfo_width(),root.winfo_rootx()+root.winfo_width())
                    self.assertLessEqual(button.winfo_rooty()+button.winfo_height(),root.winfo_rooty()+root.winfo_height())
                self.assertEqual(int(app.body_canvas.itemcget(app.body_window,"width")),app.body_canvas.winfo_width())
                app.body_canvas.yview_moveto(1);root.update()
                footer_bottom=app.footer_label.winfo_rooty()+app.footer_label.winfo_height()
                viewport_bottom=app.body_canvas.winfo_rooty()+app.body_canvas.winfo_height()
                self.assertLessEqual(footer_bottom,viewport_bottom+2)
                self.assertGreater(app.footer_label.winfo_rooty(),app.body_canvas.winfo_rooty())
        finally:app.close()

    def test_local_cycle_controls_validation_and_close(self):
        root=tk.Tk();app=Dashboard(root);errors=[]
        # This scheduling test uses an explicit fixture, independent of the
        # operator's saved production values and animation calibration.
        app.sensor_mode.set('AUTO');app.feed_enabled.set(True)
        for key,value in {'hold':'3','delay':'1','feed':'1','revolution':'4','switch_guard':'0'}.items():
            app.variables[key].set(value)
        root.report_callback_exception=lambda *args:errors.append(args)
        def check():
            try:
                self.assertTrue(root.winfo_viewable())
                app.variables["feed"].set("bad");app.buttons["START"].invoke()
                self.assertEqual(app.engine.state,"IDLE");self.assertTrue(app.error)
                app.variables["feed"].set("1");app.variables["target"].set("2")
                app.buttons["START"].invoke();app.engine.advance(6500);app.render()
                self.assertTrue(app.engine.feed_on);self.assertTrue(app.engine.crank_on)
                app.buttons["PAUSE"].invoke();self.assertEqual(app.engine.state,"PAUSED")
                app.buttons["RESUME"].invoke();self.assertEqual(app.engine.state,"RUN")
                app.buttons["ESTOP"].invoke();self.assertEqual(app.engine.state,"ERROR")
                app.buttons["RESET"].invoke();self.assertEqual(app.engine.state,"IDLE")
                app.buttons["START"].invoke();app.engine.advance(19000);app.render()
                self.assertEqual(app.engine.state,"COMPLETE");self.assertEqual(float(app.progress["value"]),100)
                app.buttons["RESET"].invoke()
                app.source.set("Arduino USB");app.port.set("");app.connect()
                self.assertTrue(app.error) # no COM port selected on this test laptop
            except BaseException as error:errors.append(error)
            finally:app.close()
        root.after(400,check);root.mainloop()
        self.assertEqual(errors,[],str(errors))

if __name__=="__main__":unittest.main()
