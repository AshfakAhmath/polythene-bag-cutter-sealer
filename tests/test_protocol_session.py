import queue
import unittest
from bench.engine import Engine,Settings
from bench.protocol import parse_line,command,ProtocolError
from bench.session import UnoSession


def status_line():
    return "STATUS "+" ".join(f"{k}={v}" for k,v in Engine().snapshot().items() if k!="angle")


class FakeWorker:
    def __init__(self,port):self.events=queue.Queue();self.sent=[];self.closed=False
    def start(self):self.events.put(("connected","TEST"))
    def send(self,text):self.sent.append(text)
    def close(self):self.closed=True


class ProtocolSessionTests(unittest.TestCase):
    def setUp(self):
        self.now=0
        self.s=UnoSession(clock=lambda:self.now,worker_factory=FakeWorker,allow_legacy=True)
        self.s.connect("TEST")
        self.w=self.s.worker
        self.s.poll()

    def ready(self):
        hello=self.w.sent[-1].split()
        self.w.events.put(("line",f"ACK {hello[1]} HELLO"))
        self.w.events.put(("line",status_line()))
        self.s.poll()
        self.assertTrue(self.s.ready)

    def test_handshake_then_set_ack_then_start(self):
        self.ready()
        self.s.start_job(Settings())
        rid=self.w.sent[-1].split()[1]
        self.assertTrue(self.w.sent[-1].startswith("SET"))
        self.w.events.put(("line",f"ACK {rid} SET"));self.s.poll()
        self.assertTrue(self.w.sent[-1].startswith("START"))

    def test_stop_cancels_queued_start(self):
        self.ready();self.s.start_job(Settings())
        rid=self.w.sent[-1].split()[1]
        self.s.action("STOP")
        self.w.events.put(("line",f"ACK {rid} SET"));self.s.poll()
        self.assertFalse(any(v.startswith("START") for v in self.w.sent))

    def test_panel_owner_rejection_gives_actionable_hint_without_starting(self):
        self.ready();self.s.start_job(Settings())
        rid=self.w.sent[-1].split()[1]
        self.w.events.put(('line',f'ERR {rid} SELECT_USB_ON_LCD'));self.s.poll()
        self.assertIn('Control source > USB',self.s.error)
        self.assertFalse(self.s.after_set)
        self.assertFalse(any(v.startswith('START') for v in self.w.sent))
        self.assertTrue(self.s.ready)

    def test_ack_timeout_disconnect(self):
        self.ready();self.s.action("START")
        self.now=1.3;self.s.poll()
        self.assertIn("acknowledgement timeout",self.s.error)
        self.assertTrue(self.w.closed)

    def test_status_timeout_disconnect(self):
        self.ready();self.now=2.1;self.s.poll()
        self.assertIn("status timeout",self.s.error)

    def test_malformed_live_status_closes_connection_and_logs_raw_line(self):
        self.ready()
        self.w.events.put(("line","STATUS proto=1 broken_token outputs=2"))
        with self.assertLogs("parallel-bench",level="ERROR") as captured:self.s.poll()
        self.assertTrue(self.w.closed)
        self.assertFalse(self.s.ready)
        self.assertIn("Malformed field",self.s.error)
        self.assertIn("broken_token"," ".join(captured.output))
        self.assertEqual(self.s.status["state"],"ERROR")
        self.assertEqual(self.s.status["feed"],0)
        self.assertEqual(self.s.status["crank"],0)

    def test_partial_first_line_can_resync_before_handshake_only(self):
        self.w.events.put(("line","STATUS damaged_token"))
        with self.assertLogs("parallel-bench",level="ERROR"):self.s.poll()
        self.assertFalse(self.s.ready)
        self.assertFalse(self.w.closed)
        self.assertFalse(any(line.startswith("START") for line in self.w.sent))
        self.ready()

    def test_startup_resync_has_limit(self):
        for _ in range(4):self.w.events.put(("line","partial_boot_line"))
        with self.assertLogs("parallel-bench",level="ERROR"):self.s.poll()
        self.assertTrue(self.w.closed)
        self.assertFalse(self.s.ready)

    def test_startup_non_ascii_resync_before_handshake(self):
        self.w.events.put(("corrupt_line",b"STATUS broken=\xe5\r"))
        with self.assertLogs("parallel-bench",level="ERROR") as captured:self.s.poll()
        self.assertFalse(self.s.ready)
        self.assertFalse(self.w.closed)
        self.assertIn("e5"," ".join(captured.output))
        self.assertFalse(any(line.startswith("START") for line in self.w.sent))
        self.ready()

    def test_live_non_ascii_faults_even_if_valid_line_follows(self):
        self.ready()
        self.w.events.put(("corrupt_line",b"STATUS broken=\xe5\r"))
        self.w.events.put(("line",status_line()))
        with self.assertLogs("parallel-bench",level="ERROR"):self.s.poll()
        self.assertFalse(self.s.ready)
        self.assertTrue(self.w.closed)
        self.assertIn("non-ASCII",self.s.error)
        self.assertEqual(self.s.status["state"],"ERROR")
        self.assertEqual(self.s.status["crank"],0)
        self.assertEqual(self.s.status["feed"],0)

    def test_mixed_startup_garbage_shares_discard_limit(self):
        for _ in range(2):self.w.events.put(("corrupt_line",b"bad=\xe5"))
        for _ in range(2):self.w.events.put(("line","partial_line"))
        with self.assertLogs("parallel-bench",level="ERROR"):self.s.poll()
        self.assertTrue(self.w.closed)
        self.assertFalse(self.s.ready)

    def test_handshake_timeout(self):
        self.now=6.1;self.s.poll()
        self.assertIn("Handshake timeout",self.s.error)

    def test_reboot_requires_new_connection(self):
        self.ready();self.w.events.put(("line","READY proto=1 outputs=0"));self.s.poll()
        self.assertIn("restarted",self.s.error)

    def test_invalid_protocol_and_unlocked_firmware(self):
        for line in ("junk", "STATUS proto=1 outputs=1", "READY proto=2 outputs=0", "ACK X START",status_line().replace("feed=0","feed=1"),status_line()+" state=IDLE"):
            with self.subTest(line=line),self.assertRaises(ProtocolError):parse_line(line)

    def test_command_encoding(self):
        self.assertEqual(command("SET",7,Settings()),"SET 7 3000 1000 1000 4000 8000 5 AUTO\n")

    def test_crank_motor_profile_handshake(self):
        hello=self.w.sent[-1].split()
        self.w.events.put(("line",f"ACK {hello[1]} HELLO"))
        self.w.events.put(("line","READY proto=1 outputs=1 profile=CRANK_BENCH"))
        self.w.events.put(("line",status_line().replace("outputs=0","outputs=1 profile=CRANK_BENCH driver=0 pwm=0").replace("mode=AUTO","mode=SWITCH")))
        self.s.poll()
        self.assertTrue(self.s.ready)
        self.assertEqual(self.s.profile,"CRANK_BENCH")
        self.assertIn("REAL CRANK",self.s.message)
        self.s.start_job(Settings(mode="SWITCH"))
        rid=self.w.sent[-1].split()[1]
        self.w.events.put(("line",f"ACK {rid} SET"));self.s.poll()
        self.assertTrue(self.w.sent[-1].startswith("START"))

    def test_parallel_profile_encodes_feed_opt_in(self):
        hello=self.w.sent[-1].split()
        self.w.events.put(("line",f"ACK {hello[1]} HELLO"))
        self.w.events.put(("line","READY proto=1 outputs=2 profile=PARALLEL_BENCH"))
        line=status_line().replace("outputs=0","outputs=2 profile=PARALLEL_BENCH driver=0 pwm=0 feed_enabled=0 feed_driver=0 feed_pwm=0").replace("mode=AUTO","mode=SWITCH")
        self.w.events.put(("line",line));self.s.poll()
        self.assertTrue(self.s.ready)
        self.s.start_job(Settings(mode="SWITCH",feed_enabled=True))
        self.assertTrue(self.w.sent[-1].endswith("SWITCH 1\n"))

    def test_missing_feed_field_is_incomplete_status_not_a_driver_mismatch(self):
        line=status_line().replace("outputs=0","outputs=2 profile=PARALLEL_BENCH driver=0 pwm=0 feed_enabled=0 feed_driver=0 feed_pwm=0").replace("mode=AUTO","mode=SWITCH")
        for damaged in (line.replace("feed_pwm=0","eed_pwm=0"),line.replace("feed_driver=0","feed_drver=0")):
            with self.subTest(line=damaged),self.assertRaisesRegex(ProtocolError,"^Incomplete status$"):
                parse_line(damaged)
        with self.assertRaisesRegex(ProtocolError,"Feed driver status mismatch"):
            parse_line(line.replace("feed_driver=0","feed_driver=1"))

        hello=self.w.sent[-1].split()
        self.w.events.put(("line",f"ACK {hello[1]} HELLO"))
        self.w.events.put(("line",line));self.s.poll()
        self.assertTrue(self.s.ready)
        self.w.events.put(("line",line.replace("feed_pwm=0","eed_pwm=0")))
        with self.assertLogs("parallel-bench",level="ERROR"):self.s.poll()
        self.assertTrue(self.w.closed)
        self.assertFalse(self.s.ready)
        self.assertIn("Incomplete status",self.s.error)
        self.assertFalse(any(sent.startswith("START") for sent in self.w.sent))

    def test_speed_capability_encodes_percent(self):
        hello=self.w.sent[-1].split()
        self.w.events.put(("line",f"ACK {hello[1]} HELLO"))
        line=status_line().replace("outputs=0","outputs=2 profile=PARALLEL_BENCH driver=0 pwm=0 feed_enabled=0 feed_driver=0 feed_pwm=0 speed_control=1 feed_speed=50").replace("mode=AUTO","mode=SWITCH")
        self.w.events.put(("line",line));self.s.poll()
        self.assertTrue(self.s.feed_speed_supported)
        self.s.start_job(Settings(mode="SWITCH",feed_speed=25))
        self.assertTrue(self.w.sent[-1].endswith("SWITCH 1 25\n"))

    def test_crank_speed_capability_encodes_both_speeds(self):
        hello=self.w.sent[-1].split()
        self.w.events.put(("line",f"ACK {hello[1]} HELLO"))
        line=status_line().replace("outputs=0","outputs=2 profile=PARALLEL_BENCH driver=0 pwm=0 feed_enabled=0 feed_driver=0 feed_pwm=0 speed_control=1 feed_speed=50 crank_speed_control=1 crank_speed=50").replace("mode=AUTO","mode=SWITCH")
        self.w.events.put(("line",line));self.s.poll()
        self.assertTrue(self.s.crank_speed_supported)
        self.s.start_job(Settings(mode="SWITCH",feed_speed=25,crank_speed=75))
        self.assertTrue(self.w.sent[-1].endswith("SWITCH 1 25 75\n"))
