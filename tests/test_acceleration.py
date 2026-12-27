from pathlib import Path
import sys
import tempfile
import threading
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock, patch

from organizer.acceleration import Reader
from organizer.run import Workspace
from test_sort import pdf


class Acceleration(TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.home = Path(folder.name)
        self.cancel = threading.Event()
        self.state = {}
        self.pic = SimpleNamespace(height=2,width=3,samples=b'\n\x00AB\x80\xff')
        self.fake = self.home/'fake.py'
        self.fake.write_text("""import sys,json,os
while True:
    line=sys.stdin.buffer.readline()
    if not line: break
    h,w=map(int,line.split())
    buf=sys.stdin.buffer.read(h*w)
    print(json.dumps(str(os.getpid())+' '+buf.hex()), flush=True)
""")

    def reader(self,gpu=True,cpu='tesseract'):
        return Reader(self.home,cpu,gpu,self.state.update,self.cancel)

    def test_persistent_process_and_binary_protocol(self):
        with patch('organizer.acceleration.GPU',sys.executable),patch('organizer.acceleration.WORKER',self.fake),self.reader() as reader:
            first = reader('a',lambda:self.pic)
            second = reader('b',lambda:self.pic)
            self.assertEqual(first,second)
            self.assertTrue(first.endswith(self.pic.samples.hex()))
            self.assertEqual(self.state['backend'],'GPU · PaddleOCR')
            proc = reader.process
        self.assertIsNotNone(proc.poll())
        with self.reader() as reader:
            self.assertEqual(reader('a',self.fail),first)
            self.assertEqual(reader.hits,1)
            self.assertIsNone(reader.process)

    def test_crash_retries_same_image_and_stays_on_cpu(self):
        self.fake.write_text('raise SystemExit(1)')
        make = Mock(return_value=self.pic)
        with patch('organizer.acceleration.GPU',sys.executable),patch('organizer.acceleration.WORKER',self.fake),patch('organizer.acceleration.tesseract',return_value='CPU result') as cpu,self.reader() as reader:
            self.assertEqual(reader('one',make),'CPU result')
            self.assertFalse(reader.gpu)
            make.assert_called_once()
            self.assertEqual(reader('two',make),'CPU result')
            self.assertEqual(cpu.call_count,2)
            self.assertIn('Tesseract',self.state['gpuWarning'])
        with self.reader(False) as reader:
            self.assertEqual(reader('one',self.fail),'CPU result')

    def test_failures_are_not_cached_and_engines_have_separate_records(self):
        with self.reader(cpu='') as reader,patch.object(reader,'predict',side_effect=ValueError):
            with self.assertRaises(OSError):
                reader('file',lambda:self.pic)
        with self.reader() as reader,patch.object(reader,'predict',return_value='GPU result') as infer:
            self.assertEqual(reader('file',lambda:self.pic),'GPU result')
            infer.assert_called_once()
        with self.reader(False) as reader,patch('organizer.acceleration.tesseract',return_value='CPU result'):
            self.assertEqual(reader('file',lambda:self.pic),'CPU result')
            self.assertEqual(reader.hits,0)

    def test_stop_while_waiting_for_worker(self):
        self.fake.write_text("import time;time.sleep(30)")
        with patch('organizer.acceleration.GPU',sys.executable),patch('organizer.acceleration.WORKER',self.fake),self.reader() as reader:
            self.cancel.set()
            with self.assertRaises(InterruptedError):
                reader('a',lambda:self.pic)
            self.assertIsNone(reader.process)

    def test_checkpoint_restart_and_changed_content(self):
        src = self.home/'src'/'Sem 3'/'IT'/'ESE'
        pdf(src/'a.pdf','Scan A')
        pdf(src/'b.pdf','Scan B')
        opts = dict(sources=[str(src)],output=str(self.home/'out'),gpu=False,ocr=True)
        def new_run():
            w = Workspace(self.home/'db')
            w.ocr = 'tesseract'
            return w
        first = new_run()
        def stop_after_one(*args):
            first.cancel.set()
            return 'Question Paper\nSubject: Chemistry\nMay 2025'
        with patch('organizer.acceleration.tesseract',side_effect=stop_after_one):
            first.start(opts).join(10)
        self.assertEqual(first.state['stage'],'cancelled')
        second = new_run()
        with patch('organizer.acceleration.tesseract',return_value='Question Paper\nSubject: Maths\nMay 2025') as cpu:
            second.start(opts).join(10)
            cpu.assert_called_once()
        self.assertEqual(second.previous['cached'],1)
        self.assertEqual(second.previous['copied'],2)
        (src/'a.pdf').unlink()
        pdf(src/'a.pdf','New Scan')
        with patch('organizer.acceleration.tesseract',return_value='Question Paper\nSubject: History\nApril 2024') as cpu:
            second.start(opts).join(10)
            cpu.assert_called_once()
        self.assertEqual(second.previous['cached'],1)
        self.assertEqual(second.previous['rows'][0]['subject'],'History')

    def test_gpu_selection_on_demand(self):
        src = self.home/'in'/'Sem 3'/'IT'/'ESE'
        pdf(src/'scan.pdf','x')
        pdf(src/'Statistics QP May 2024.pdf','x')
        w = Workspace(self.home/'settings')
        w.ocr = ''
        with patch('organizer.run.available',return_value=True),patch.object(Reader,'predict',return_value='Question Paper\nSubject: History\nMay 2024') as predict:
            self.assertTrue(w.snapshot()['hasGPU'])
            w.start(dict(sources=[str(src)],output=str(self.home/'out'))).join(10)
            predict.assert_called_once()
        self.assertEqual(w.previous['review'],0)
        self.assertEqual(w.previous['copied'],2)
        self.assertEqual(w.state['backend'],'GPU · PaddleOCR')
