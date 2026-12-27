"""Use one reusable CUDA model and checkpoint completed OCR by PDF content."""
from concurrent.futures import ThreadPoolExecutor, TimeoutError
from pathlib import Path
import json
import os
import sqlite3
import subprocess

BASE = Path(__file__).resolve().parent.parent
GPU = BASE/'.gpu'/'Scripts'/'python.exe'
WORKER = BASE/'organizer'/'gpu_worker.py'
FLAGS = getattr(subprocess,'CREATE_NO_WINDOW',0)


def available():
    return GPU.is_file() and (BASE/'.gpu'/'verified').is_file()


def tesseract(executable, picture):
    result = subprocess.run([executable,'stdin','stdout','-l','eng'],input=picture.tobytes('png'),
                            capture_output=True,timeout=45,check=True,creationflags=FLAGS,
                            env=dict(os.environ,OMP_THREAD_LIMIT='2'))
    return result.stdout.decode('utf-8','replace')[:3500]


class Reader:
    def __init__(self,home,cpu,gpu,report,cancel):
        self.cpu,self.gpu,self.report,self.cancel = cpu,gpu,report,cancel
        self.home = home
        self.process = None
        self.pool = None
        self.hits = 0
        self.db = sqlite3.connect(home/'ocr.sqlite')
        self.db.execute('CREATE TABLE IF NOT EXISTS pages (engine TEXT, hash TEXT, header TEXT, PRIMARY KEY(engine,hash))')

    def __enter__(self):
        return self

    def __exit__(self,*args):
        self.stop_worker()
        self.db.close()

    def stop_worker(self):
        if self.process:
            if self.process.poll() is None:
                self.process.kill()
            self.process.wait()
            self.process.stdin.close()
            self.process.stdout.close()
            self.process = None
        if self.pool:
            self.pool.shutdown()
            self.pool = None

    def predict(self,picture):
        if not self.process:
            self.report(backend='Loading GPU model')
            with (self.home/'gpu.log').open('wb') as log:
                self.process = subprocess.Popen([str(GPU),str(WORKER)],stdin=subprocess.PIPE,
                        stdout=subprocess.PIPE,stderr=log,creationflags=FLAGS)
            self.pool = ThreadPoolExecutor(max_workers=1)
        proc = self.process
        packet = f'{picture.height} {picture.width}\n'.encode()+picture.samples
        def exchange():
            proc.stdin.write(packet)
            proc.stdin.flush()
            value = json.loads(proc.stdout.readline())
            if not isinstance(value,str):
                raise ValueError('Invalid OCR worker response')
            return value
        task = self.pool.submit(exchange)
        for _ in range(240):
            if self.cancel.is_set():
                raise InterruptedError('Stopped')
            try:
                return task.result(timeout=.5)
            except TimeoutError:
                continue
        raise TimeoutError('GPU worker timed out')

    def __call__(self,fingerprint,render):
        picture = None
        while True:
            mode = 'paddle-mobile-v1' if self.gpu else 'tesseract-eng-v1'
            saved = self.db.execute('SELECT header FROM pages WHERE engine=? AND hash=?',
                                    (mode,fingerprint)).fetchone()
            if saved:
                self.hits += 1
                self.report(cached=self.hits)
                return saved[0]
            if not self.gpu and not self.cpu:
                raise OSError('No OCR backend')
            if picture is None:
                picture = render()
            if self.gpu:
                try:
                    text = self.predict(picture)
                    self.report(backend='GPU · PaddleOCR')
                except (OSError,ValueError,subprocess.SubprocessError):
                    self.gpu = False
                    self.stop_worker()
                    if self.cancel.is_set():
                        raise InterruptedError('Stopped')
                    self.report(backend='CPU · Tesseract' if self.cpu else 'OCR unavailable',
                                gpuWarning='GPU OCR failed. '+('Using Tesseract.' if self.cpu else 'No Tesseract fallback installed.')+' Check gpu.log.')
                    continue
            else:
                self.report(backend='CPU · Tesseract')
                text = tesseract(self.cpu,picture)
            with self.db:
                self.db.execute('INSERT OR REPLACE INTO pages VALUES (?,?,?)',(mode,fingerprint,text))
            return text
