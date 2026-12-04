import unittest

from bench.engine import Settings
from bench.protocol import frame_payload,unframe,parse_line,command,FrameError,ProtocolError,SERIAL_BAUD
from bench.session import UnoSession
from tests.test_protocol_session import FakeWorker


def checked_status(sequence=1, state="IDLE", flags=0, elapsed=0):
    return frame_payload(f"S,{sequence},{state},{elapsed},0,0,5,{flags},NONE,50,50,{elapsed}").strip()


class CheckedProtocolTests(unittest.TestCase):
    def test_v14_upper_repeat_guard_keeps_existing_status_capabilities(self):
        ready=parse_line(frame_payload('R,2,14'))
        self.assertEqual(ready['firmware'],'parallel_controller_14')
        self.assertEqual(ready['upper_control'],1);self.assertEqual(ready['upper_latch_control'],1)

    def test_v13_lower_click_consistency_retains_same_capabilities(self):
        ready=parse_line(frame_payload('R,2,13'))
        self.assertEqual(ready['firmware'],'parallel_controller_13')
        self.assertEqual(ready['upper_control'],1);self.assertEqual(ready['upper_latch_control'],1)

    def test_v12_latch_permission_accepts_released_upper_but_keeps_interlocks(self):
        ready=parse_line(frame_payload('R,2,12'))
        self.assertEqual(ready['upper_latch_control'],1)
        valid='S,1,FEED,100,100,0,5,84,NONE,50,50,100,500,0,0,0,1'
        item=parse_line(frame_payload(valid))
        self.assertEqual((item['feed'],item['crank'],item['upper'],item['upper_latched']),(1,0,0,1))
        for bad in (valid[:-1]+'0',valid.replace(',84,',',124,'),valid.replace(',84,',',85,'),
                    valid.replace(',84,',',86,'),valid.replace(',FEED,',',RUN,'),valid[:-1]+'2'):
            with self.subTest(bad=bad),self.assertRaises(ProtocolError):parse_line(frame_payload(bad))

    def test_v11_upper_switch_capability_and_sequential_interlock_status(self):
        ready=parse_line(frame_payload('R,2,11'))
        self.assertEqual(ready['upper_control'],1)
        valid='S,1,FEED,100,100,0,5,84,NONE,50,50,100,500,0,1,1'
        item=parse_line(frame_payload(valid))
        self.assertEqual((item['feed'],item['crank'],item['upper']),(1,0,1))
        for bad in (valid.replace(',84,',',124,'),valid[:-3]+'0,1',valid[:-1]+'0',
                    valid.replace(',84,',',85,'),valid.replace(',84,',',86,'),valid.replace(',FEED,',',RUN,')):
            with self.subTest(bad=bad),self.assertRaises(ProtocolError):parse_line(frame_payload(bad))

    def test_v10_keep_settings_firmware_keeps_motor_capabilities(self):
        ready=parse_line(frame_payload('R,2,10'))
        self.assertEqual(ready['firmware'],'parallel_controller_10')
        for capability in ('speed_control','crank_speed_control','switch_guard_control'):
            self.assertEqual(ready[capability],1)

    def test_v9_alarm_firmware_keeps_motor_capabilities(self):
        ready=parse_line(frame_payload('R,2,9'))
        self.assertEqual(ready['firmware'],'parallel_controller_9')
        for capability in ('speed_control','crank_speed_control','switch_guard_control'):
            self.assertEqual(ready[capability],1)

    def test_v8_factory_reset_firmware_keeps_motor_capabilities(self):
        ready=parse_line(frame_payload('R,2,8'))
        self.assertEqual(ready['firmware'],'parallel_controller_8')
        for capability in ('speed_control','crank_speed_control','switch_guard_control'):
            self.assertEqual(ready[capability],1)

    def test_v6_guard_capability_checked_status_and_settings(self):
        ready=parse_line(frame_payload('R,2,6'))
        self.assertEqual(ready['switch_guard_control'],1)
        status=parse_line(frame_payload('S,123,RUN,400,200,0,5,40,NONE,50,50,600,500,3'))
        self.assertEqual(status['switch_guard'],500)
        self.assertEqual(status['ignored_switch'],3)
        packet=command('SET',7,Settings(mode='SWITCH',switch_guard=500),include_feed=True,include_speed=True,include_crank_speed=True,include_switch_guard=True,framed=True)
        self.assertTrue(unframe(packet).endswith(',SWITCH,1,50,50,500'))
        for tail in ('1001,0','500,4294967296','500,-1'):
            with self.assertRaises(ProtocolError):parse_line(frame_payload('S,123,RUN,400,200,0,5,40,NONE,50,50,600,'+tail))
    def test_independent_crc_known_vector_and_status(self):
        self.assertEqual(frame_payload("123456789"),"@123456789*29B1\n")
        self.assertEqual(unframe("@123456789*29B1"),"123456789")
        self.assertEqual(parse_line(frame_payload("R,2,5"))["firmware"],"parallel_controller_5")
        line=checked_status(65535,"RUN",flags=40,elapsed=1234)
        status=parse_line(line)
        self.assertEqual(status["sequence"],65535)
        self.assertEqual(status["crank"],1)
        self.assertEqual(status["driver"],1)
        self.assertEqual(status["pwm"],128)
        self.assertEqual(status["feed_driver"],0)
        self.assertLess(len(line),100)
        self.assertEqual(SERIAL_BAUD,38400)

    def test_every_single_byte_deletion_and_mutation_rejected(self):
        for original in (checked_status(123,"RUN",40,1234),frame_payload("C,SET,12,3000,1000,1000,4000,30000,5,SWITCH,1,65,80").strip()):
            for position in range(len(original)):
                with self.subTest(position=position,frame=original),self.assertRaises(FrameError):
                    unframe(original[:position]+original[position+1:])
                changed=original[:position]+chr(ord(original[position])^1)+original[position+1:]
                with self.subTest(changed=changed),self.assertRaises(FrameError):unframe(changed)

    def test_valid_checksum_does_not_bypass_semantic_interlocks(self):
        for payload in ("S,1,RUN,1000,0,0,5,4,NONE,50,50,1000", # Feed without crank/enable
                        "S,1,IDLE,0,0,0,5,40,NONE,50,50,0",  # Drive in IDLE
                        "S,1,RUN,0,0,0,5,0,NOE,50,50,0",   # Damaged fault word with new checksum
                        "S,65536,IDLE,0,0,0,5,0,NONE,50,50,0"):
            with self.subTest(payload=payload),self.assertRaises(ProtocolError):parse_line(frame_payload(payload))


class CheckedSessionTests(unittest.TestCase):
    def test_latch_capability_cannot_downgrade_to_v11_held_upper_shape(self):
        session=UnoSession(clock=lambda:0,worker_factory=FakeWorker)
        session.connect('TEST');session.poll();worker=session.worker
        hello_id=unframe(worker.sent[-1]).split(',')[2]
        for payload in ('R,2,12','S,0,IDLE,0,0,0,5,16,NONE,50,50,0,500,0,0,0,0',f'A,{hello_id},HELLO'):
            worker.events.put(('line',frame_payload(payload).strip()))
        session.poll();self.assertTrue(session.ready);self.assertTrue(session.upper_latch_supported)
        worker.events.put(('line',frame_payload('S,1,IDLE,0,0,0,5,16,NONE,50,50,0,500,0,0,0').strip()))
        with self.assertLogs('parallel-bench',level='ERROR'):session.poll()
        self.assertFalse(session.ready);self.assertTrue(worker.closed)

    def test_upper_capability_cannot_be_silently_removed_by_old_status_shape(self):
        session=UnoSession(clock=lambda:0,worker_factory=FakeWorker)
        session.connect('TEST');session.poll();worker=session.worker
        hello_id=unframe(worker.sent[-1]).split(',')[2]
        for payload in ('R,2,11','S,0,IDLE,0,0,0,5,16,NONE,50,50,0,500,0,0,0',f'A,{hello_id},HELLO'):
            worker.events.put(('line',frame_payload(payload).strip()))
        session.poll();self.assertTrue(session.ready);self.assertTrue(session.upper_supported)
        worker.events.put(('line',checked_status(1)))
        with self.assertLogs('parallel-bench',level='ERROR'):session.poll()
        self.assertFalse(session.ready);self.assertTrue(worker.closed)

    def test_switch_guard_only_encoded_when_current_firmware_supports_it(self):
        self.assertFalse(self.session.switch_guard_supported)
        self.session.start_job(Settings(mode='SWITCH',switch_guard=500))
        self.assertEqual(len(unframe(self.worker.sent[-1]).split(',')),13)
        self.setUp()
        self.worker.events.put(('line',frame_payload('S,101,IDLE,0,0,0,5,0,NONE,50,50,0,0,0').strip()))
        self.session.poll();self.assertTrue(self.session.switch_guard_supported)
        self.session.start_job(Settings(mode='SWITCH',switch_guard=500))
        self.assertTrue(unframe(self.worker.sent[-1]).endswith(',500'))
    def setUp(self):
        self.now=0
        self.session=UnoSession(clock=lambda:self.now,worker_factory=FakeWorker)
        self.session.connect("TEST")
        self.worker=self.session.worker
        self.session.poll()
        hello_id=unframe(self.worker.sent[-1]).split(',')[2]
        self.worker.events.put(("line",frame_payload("R,2,5").strip()))
        self.worker.events.put(("line",checked_status(100)))
        self.worker.events.put(("line",frame_payload(f"A,{hello_id},HELLO").strip()))
        self.session.poll()
        self.assertTrue(self.session.ready)

    def status(self,sequence,delta=.1):
        self.now+=delta
        self.worker.events.put(("line",checked_status(sequence)))
        self.session.poll()

    def test_one_damaged_frame_recovers_only_after_verified_fresh_status(self):
        self.now=.1
        before=dict(self.session.status)
        self.worker.events.put(("line",checked_status(101).replace("IDLE","ILE")))
        with self.assertLogs("parallel-bench",level="ERROR"):self.session.poll()
        self.assertTrue(self.session.ready)
        self.assertEqual(self.session.status,before)
        self.assertEqual(self.session.last_status,0)
        self.assertEqual(self.session.damaged_total,1)
        self.status(102)
        self.assertEqual(self.session.last_status,.2)
        self.assertEqual(self.session.bad_streak,0)
        self.assertIn("recovered packets: 1",self.session.message)

    def test_four_bad_frames_stop_even_when_checksum_valid_acks_arrive(self):
        for index in range(4):
            self.now+=.08
            self.worker.events.put(("line",checked_status(101+index).replace("IDLE","ILE")))
            self.worker.events.put(("line",frame_payload("A,555,PING").strip()))
            with self.assertLogs("parallel-bench",level="ERROR"):self.session.poll()
        self.assertFalse(self.session.ready)
        self.assertTrue(self.worker.closed)
        self.assertEqual(self.session.status['crank'],0)

    def test_non_ascii_and_lost_frame_start_are_bounded_not_accepted(self):
        self.now=.1
        self.worker.events.put(("corrupt_line",b"@S,102,ID\xffLE*1234"))
        self.worker.events.put(("line",checked_status(102)[1:]))
        with self.assertLogs("parallel-bench",level="ERROR"):self.session.poll()
        self.assertTrue(self.session.ready)
        self.assertEqual(self.session.damaged_total,2)
        self.status(103)
        self.assertEqual(self.session.last_sequence,103)

    def test_stale_status_stops_even_with_clean_acks_or_duplicate_status(self):
        self.now=.51
        self.worker.events.put(("line",checked_status(100)))
        self.worker.events.put(("line",frame_payload("A,555,PING").strip()))
        with self.assertLogs("parallel-bench",level="ERROR"):self.session.poll()
        self.assertFalse(self.session.ready)
        self.assertIn("status timeout",self.session.error)

    def test_backwards_sequence_or_ready_does_not_auto_resume(self):
        for line in (checked_status(99),frame_payload("R,2,5").strip()):
            with self.subTest(line=line):
                self.setUp()
                self.worker.events.put(("line",line))
                with self.assertLogs("parallel-bench",level="ERROR"):self.session.poll()
                self.assertFalse(self.session.ready)
                self.assertFalse(any("C,START," in p for p in self.worker.sent))

    def test_checksum_valid_unsafe_status_fails_immediately(self):
        self.worker.events.put(("line",checked_status(101,"IDLE",flags=40)))
        with self.assertLogs("parallel-bench",level="ERROR"):self.session.poll()
        self.assertTrue(self.worker.closed)

    def test_production_session_does_not_accept_unprotected_firmware(self):
        session=UnoSession(clock=lambda:self.now,worker_factory=FakeWorker)
        session.connect('TEST');worker=session.worker;session.poll()
        worker.events.put(('line','READY proto=1 outputs=2 profile=PARALLEL_BENCH'))
        with self.assertLogs('parallel-bench',level='ERROR'):session.poll()
        self.assertFalse(session.ready)
        self.assertTrue(worker.closed)
        self.assertIn('Outdated',session.error)
        self.assertFalse(any('C,START,' in p for p in worker.sent))

    def test_lost_set_ack_retries_same_id_and_start_sent_only_once(self):
        self.session.start_job(Settings(mode="SWITCH"))
        original=self.worker.sent[-1]
        payload=unframe(original).split(',')
        self.assertEqual(payload[:2],["C","SET"])
        self.status(101,delta=.26)
        self.assertEqual(self.worker.sent[-1],original)
        self.assertEqual(self.worker.sent.count(original),2)
        self.worker.events.put(("line",frame_payload(f"A,{payload[2]},SET").strip()))
        self.session.poll()
        start=[p for p in self.worker.sent if "C,START," in p]
        self.assertEqual(len(start),1)
        self.worker.events.put(("line",frame_payload(f"A,{payload[2]},SET").strip()))
        self.session.poll()
        self.assertEqual(len([p for p in self.worker.sent if "C,START," in p]),1)

    def test_stop_cancels_pending_start_chain(self):
        self.session.start_job(Settings(mode="SWITCH"))
        rid=unframe(self.worker.sent[-1]).split(',')[2]
        self.session.action("STOP")
        self.worker.events.put(("line",frame_payload(f"A,{rid},SET").strip()))
        self.session.poll()
        self.assertFalse(any("C,START," in p for p in self.worker.sent))

    def test_lost_motion_command_is_not_retried_after_stop(self):
        self.session.action('START')
        start_packet=self.worker.sent[-1]
        self.session.action('STOP')
        self.status(101,delta=.3)
        self.assertEqual(self.worker.sent.count(start_packet),1)
        with self.assertRaises(ValueError):self.session.start_job(Settings(mode='SWITCH'))

    def test_ack_retry_count_and_original_deadline_still_stop(self):
        self.session.action('START');packet=self.worker.sent[-1]
        for sequence in range(101,106):
            self.status(sequence,delta=.24)
            self.assertTrue(self.session.ready)
        self.assertEqual(self.worker.sent.count(packet),3) # Initial + two retries
        self.now=1.21
        self.worker.events.put(('line',checked_status(106)))
        with self.assertLogs('parallel-bench',level='ERROR'):self.session.poll()
        self.assertFalse(self.session.ready)
        self.assertIn('acknowledgement timeout',self.session.error)

    def test_sequence_wrap_and_minute_of_isolated_corruption(self):
        # Refresh verified data after each isolated lost byte. Acks are supplied
        # for host heartbeats; no automatic motion command may be generated.
        for sequence in range(101,701):
            self.now+=.1
            line=checked_status(sequence)
            if sequence%17==0:line=line[:10]+line[11:]
            self.worker.events.put(('line',line))
            for rid,(verb,_) in list(self.session.pending.items()):
                self.worker.events.put(('line',frame_payload(f'A,{rid},{verb}').strip()))
            if sequence%17==0:
                with self.assertLogs('parallel-bench',level='ERROR'):self.session.poll()
            else:self.session.poll()
            self.assertTrue(self.session.ready)
        self.assertGreater(self.session.damaged_total,30)
        self.assertFalse(any('C,START,' in p for p in self.worker.sent))
        self.session.last_sequence=65535
        self.status(0)
        self.assertTrue(self.session.ready)
        self.assertEqual(self.session.last_sequence,0)
