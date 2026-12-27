"""End-to-end checks for the local service, independent of browser and desktop."""
from http.client import HTTPConnection
from pathlib import Path
import json
import re
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

from app import create_server,UI
from test_sort import pdf


class Service(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.server = create_server(self.base/'workspace')
        threading.Thread(target=self.server.serve_forever,kwargs={'poll_interval':0.03},daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)

    def request(self,path,body=None,**overrides):
        headers = {'Origin':'http://'+self.server.host,'X-zPYQ':self.server.token,**overrides}
        conn = HTTPConnection(self.server.host,timeout=10)
        try:
            conn.request('POST' if body is not None else 'GET',path,json.dumps(body) if body is not None else None,headers)
            response = conn.getresponse()
            payload = response.read()
            return response.status,json.loads(payload) if body is not None else payload
        finally:
            conn.close()

    def test_local_only(self):
        self.assertEqual(self.request('/state',{},Origin='https://example.invalid')[0],403)
        self.assertEqual(self.request('/rows',{},**{'X-zPYQ':'bad'})[0],403)
        self.assertEqual(self.request('/state',{},Host='example.invalid')[0],403)
        self.assertEqual(self.request('/../app.py')[0],404)
        self.assertEqual(self.request('/state',{})[0],200)

    def test_controls_and_resources(self):
        for path in ('/','/app.js','/style.css'):
            self.assertEqual(self.request(path)[0],200)
        html = (UI/'index.html').read_text(encoding='utf-8')
        js = (UI/'app.js').read_text(encoding='utf-8')
        ids = re.findall(r'\bid="([^"]+)"',html)
        self.assertEqual(len(ids),len(set(ids)))
        refs = set(re.findall(r"(?:\$|on|show|txt)\('([a-zA-Z]+)'",js))
        self.assertFalse(refs-set(ids),refs-set(ids))

    def test_single_action_runs_to_completion(self):
        src = self.base/'in'/'Sem 3'/'IT'/'ESE'
        output = self.base/'out'
        pdf(src/'Physics QP May 2025.pdf')
        pdf(src/'Physics AK May 2025.pdf','Answer Key')
        pdf(src/'file.pdf','Unclear')
        code, _ = self.request('/start',dict(sources=[str(src)],output=str(output),ocr=False))
        self.assertEqual(code,200)
        for _ in range(100):
            status = self.request('/state',{})[1]
            if not status['running']:
                break
            time.sleep(.01)
        self.assertEqual(status['stage'],'complete')
        self.assertEqual((status['last']['copied'],status['last']['paired'],status['last']['review']),(2,1,1))
        rows = self.request('/rows',{})[1]
        index = next(i for i,r in enumerate(rows) if r['reason'])
        self.assertEqual(self.request('/resolve',dict(index=index,subject='Math',academic='2024-25',sem='1',branch='COMP',exam='ESE'))[0],200)
        self.assertEqual(self.request('/state',{})[1]['last']['review'],0)
        with patch('app.open_local') as launch:
            self.assertEqual(self.request('/open',dict(kind='folder'))[0],200)
            launch.assert_called_once_with(str(output),True)
        self.assertEqual(self.request('/open',dict(index=-1))[0],400)
        self.assertEqual(self.request('/start',dict(sources=[str(src)],output=str(src)))[0],400)
