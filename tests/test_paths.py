"""Discovery must preserve trailing spaces and continue past missing children."""
import os
import tempfile
import unittest
from pathlib import PureWindowsPath, Path
from unittest.mock import patch

from organizer.files import windows_exact, native
from organizer.run import Workspace
from test_sort import pdf


class Paths(unittest.TestCase):
    def test_verbatim_drive_and_unc(self):
        for name,expected in [
            ('D:\\Archive\\Sem VIII ', '\\\\?\\D:\\Archive\\Sem VIII '),
            ('\\\\server\\papers\\May. ', '\\\\?\\UNC\\server\\papers\\May. '),
        ]:
            path = windows_exact(PureWindowsPath(name))
            self.assertEqual(str(path),expected)
            self.assertEqual(windows_exact(path),path)

    def test_similarly_named_folders(self):
        with tempfile.TemporaryDirectory() as d:
            base = Path(d).resolve()
            src = base/'input'
            original = pdf(src/'May 2024'/'Physics QP.pdf')
            unusual = native(src/'May 2024 ')
            unusual.mkdir()
            try:
                second = unusual/'Chemistry QP.pdf'
                second.write_bytes(original.read_bytes())
                w = Workspace(base/'state')
                w.start(dict(sources=[str(src)],output=str(base/'Sorted'),ocr=False)).join()
                self.assertEqual(w.previous['total'],2)
                self.assertEqual(w.previous['failed'],0)
                self.assertEqual(w.previous['warningCount'],0)
                self.assertEqual({r['subject'] for r in w.previous['rows']},{'Physics','Chemistry'})
            finally:
                (unusual/'Chemistry QP.pdf').unlink(missing_ok=True)
                unusual.rmdir()

    def test_folder_disappears_during_scan(self):
        with tempfile.TemporaryDirectory() as d:
            base = Path(d).resolve()
            src = base/'input'
            gone = src/'missing'
            gone.mkdir(parents=True)
            pdf(src/'fine'/'Sem 3'/'IT'/'ESE'/'Physics QP 2025.pdf')
            scan = os.scandir
            def simulate(path):
                if path == native(gone):
                    raise FileNotFoundError(2,'Folder unavailable',str(path))
                return scan(path)
            w = Workspace(base/'state')
            with patch('organizer.files.os.scandir',side_effect=simulate):
                w.start(dict(sources=[str(src)],output=str(base/'sorted'),ocr=False)).join()
            self.assertEqual(w.previous['copied'],1)
            self.assertEqual(w.previous['warningCount'],1)
            self.assertIn('missing',w.previous['warnings'][0])
