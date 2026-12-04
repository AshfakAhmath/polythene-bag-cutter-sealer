import queue
import unittest
import serial
from bench.serial_worker import SerialWorker
from bench.protocol import frame_payload,command


class SerialWorkerTests(unittest.TestCase):
    def test_lost_newline_resynchronizes_and_close_uses_checked_stop(self):
        opened=[];writes=[]
        def factory(port,**kwargs):
            self.assertEqual(kwargs['baudrate'],38400)
            connection=serial.serial_for_url(port,**kwargs)
            original_write=connection.write
            def record(data):writes.append(data);return original_write(data)
            connection.write=record
            opened.append(connection);return connection
        worker=SerialWorker('loop://',serial_factory=factory);worker.start()
        try:
            self.assertEqual(worker.events.get(timeout=2)[0],'connected')
            worker.checked_transport=True
            prefix=frame_payload('A,1,HELLO').rstrip('\n')
            clean=frame_payload('A,2,PING')
            opened[0].write((prefix+clean).encode('ascii'))
            self.assertEqual(worker.events.get(timeout=2),('framing_loss',prefix.encode('ascii')))
            self.assertEqual(worker.events.get(timeout=2),('line',clean.strip()))
        finally:
            worker.close();worker.thread.join(timeout=2)
        self.assertFalse(worker.thread.is_alive())
        self.assertEqual(writes[-1],command('STOP',0,framed=True).encode('ascii'))

    def test_non_ascii_frame_preserved_then_next_line_decoded(self):
        opened=[]
        def factory(port,**kwargs):
            connection=serial.serial_for_url(port,**kwargs);opened.append(connection);return connection
        worker=SerialWorker("loop://",serial_factory=factory);worker.start()
        try:
            self.assertEqual(worker.events.get(timeout=2)[0],"connected")
            opened[0].write(b"STATUS broken=\xe5\r\nACK 1 HELLO\r\n")
            self.assertEqual(worker.events.get(timeout=2),("corrupt_line",b"STATUS broken=\xe5\r"))
            self.assertEqual(worker.events.get(timeout=2),("line","ACK 1 HELLO"))
        finally:
            worker.close();worker.thread.join(timeout=2)
        self.assertFalse(worker.thread.is_alive())

    def test_pyserial_loopback_roundtrip_and_close(self):
        worker=SerialWorker("loop://",serial_factory=lambda port,**kwargs:serial.serial_for_url(port,**kwargs))
        worker.start()
        try:
            self.assertEqual(worker.events.get(timeout=2)[0],"connected")
            worker.send("HELLO 1\n")
            self.assertEqual(worker.events.get(timeout=2),("line","HELLO 1"))
        finally:
            worker.close();worker.thread.join(timeout=2)
        self.assertFalse(worker.thread.is_alive())

    def test_open_failure_reported_without_thread_leak(self):
        def fail(*args,**kwargs):raise OSError("port unavailable")
        worker=SerialWorker("FAKE",serial_factory=fail);worker.start()
        self.assertEqual(worker.events.get(timeout=2),("error","port unavailable"))
        worker.thread.join(timeout=2)
        self.assertFalse(worker.thread.is_alive())
