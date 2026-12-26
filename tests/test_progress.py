import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from pyq_vault.progress import TaskProgress
from pyq_vault.engine import classify
from pyq_vault.store import Catalog
from test_vault import pdf


class ProgressTests(unittest.TestCase):
    def test_counts_and_estimate(self):
        state=TaskProgress.begin("Finding files",True,now=0)
        state.update(0,4,"Reading",now=2)
        state.update(1,4,"Reading",now=7)
        self.assertIn("3 remaining",state.counts)
        self.assertEqual(state.percent,25)
        self.assertIn("15s",state.timing(now=8))
        state.update(4,4,"Read",now=20)
        state.update(4,0,"Matching",now=20)
        self.assertTrue(state.indeterminate)
        self.assertIn("4/4",state.counts)
        state.finish(dict(found=4,scanned=4,errors=0),now=22)
        self.assertEqual(state.percent,100)
        self.assertFalse(state.indeterminate)

    def test_cancel(self):
        state=TaskProgress.begin("Scan",True,now=0)
        state.cancel()
        state.finish(dict(found=10,scanned=2,errors=0,cancelled=True),now=4)
        self.assertEqual(state.percent,20)
        self.assertIn("cancelled",state.status)

    def test_classification(self):
        def reason(text,name="paper.pdf"):
            p=classify(text,name)|dict(hash="ok",error="",confirmed=0)
            return Catalog.review_reason(p)
        self.assertEqual(reason("Question Paper\nSubject: Data Structures\nWinter 2025"),"")
        self.assertEqual(reason("Question Paper\nData Structures\nWinter 2025","Data_Structures_2025.pdf"),"")
        self.assertEqual(reason("Question Paper\nDS401 - Data Structures\nDec 2025"),"")
        self.assertEqual(reason("Question Paper\nSubject: Data Structures\nWinter 2025","Winter_2024.pdf"),"Conflicting years")
        self.assertEqual(reason("Question Paper\nSubject: Data Structures"),"Missing year")
        self.assertEqual(reason("Syllabus\nUnit 1"),"Other PDFs")
        self.assertEqual(reason(""),"Needs OCR")
        self.assertEqual(reason("Question Paper\nWinter 2025","Data_Structures_2025.pdf"),"Unclear subject")

    def test_cached_reclassification_and_progress(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            source=pdf(root/"sample.pdf","Question Paper\nSubject: Data Structures\nWinter 2025")
            db=Catalog(root/"test.db")
            events=[]
            result=db.scan([root],ocr=False,progress=lambda *args:events.append(args))
            self.assertFalse(result["cancelled"])
            self.assertTrue(any("Reading page 1/1" in event[2] for event in events))
            self.assertTrue(any(event[:2]==(1,1) for event in events))
            with patch("pyq_vault.store.extract_pdf",side_effect=AssertionError):
                self.assertEqual(db.resuggest(),1)
            self.assertTrue(db.ready(db.all()[0]))
            self.assertTrue(source.exists())

    def test_cancel_during_scan(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            for name in ("a","b"): pdf(root/(name+".pdf"),"Question Paper")
            db=Catalog(root/"test.db")
            events=[]
            result=db.scan([root],ocr=False,progress=lambda *args:events.append(args),
                           cancelled=lambda:any(e[:2]==(1,2) for e in events))
            self.assertTrue(result["cancelled"])
            self.assertEqual(result["scanned"],1)
            self.assertEqual(len(db.all()),1)
