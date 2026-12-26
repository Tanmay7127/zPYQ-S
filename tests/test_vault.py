import os
import shutil
import tempfile
import unittest
from pathlib import Path
import fitz
from openpyxl import load_workbook
from pyq_vault.engine import (classify, extract_pdf, extract_questions, parse_syllabus, build_analysis, sha256,
                              safe_component, tesseract_path, UNKNOWN)
from pyq_vault.store import Catalog
from pyq_vault.exports import inventory, analysis_workbook, merge_pdfs

SAMPLE = """Example University
Program: B.Tech Data Science
Semester: IV
Subject: Statistics for Data Science
Subject Code: DS401
End Semester Examination - Winter {year}
Maximum Marks: 60
Q1. Explain the concept of hypothesis testing. [5]
Q2. Define probability distribution and give an example. (6 marks)
Q3. Explain regression analysis and its assumptions. (4)
Q4. Describe the normal distribution with its parameters.
"""
PROFILE={"subject":"Statistics for Data Science","code":"DS401","semester":"4",
         "institution":"Example University","program":"B.Tech Data Science",
         "aliases":["Statistics","STATS"],"units":{"Unit 1":["probability distribution","normal distribution"],"Unit 2":["hypothesis testing","regression analysis"]}}

def pdf(path,text,tag=None):
    path=Path(path); path.parent.mkdir(parents=True,exist_ok=True)
    with fitz.open() as doc:
        page=doc.new_page()
        y=70
        for line in text.splitlines():
            page.insert_text((48,y),line,fontsize=12); y+=22
        if tag: doc.set_metadata({"title":tag})
        doc.save(str(path))
    return path

class VaultTest(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.root=Path(self.temp.name)
        self.src=self.root/"input"
        self.out=self.root/"organized"
        self.src.mkdir()
        self.db=Catalog(self.root/"db.sqlite")
        self.db.save_profile(PROFILE)
    def tearDown(self): self.temp.cleanup()
    def scan(self):
        return self.db.scan([self.src],self.out,ocr=False)
    def create(self,year=2025,name="file.pdf",tag=None):
        return pdf(self.src/name,SAMPLE.format(year=year),tag)
    def test_classification(self):
        p=classify(SAMPLE.format(year=2025), "file.pdf",[PROFILE])
        for k,v in {"subject":PROFILE["subject"],"semester":"4","year":"2025","session":"Winter","code":"DS401","exam":"End Sem"}.items():
            self.assertEqual(p[k],v)
        self.assertTrue(p["paper_like"])
        self.assertGreaterEqual(p["confidence"],90)
    def test_unknown_and_nonpaper(self):
        p=classify("Syllabus\nCourse Outline\nUnit 1: Topics","unknown.pdf")
        self.assertFalse(p["paper_like"])
        self.assertEqual(p["subject"],UNKNOWN)
    def test_profile_alias(self):
        text="Question Paper\nSTATS\nWinter 2025\nMaximum Marks: 50"
        p=classify(text,"x.pdf",[PROFILE])
        self.assertEqual(p["subject"],PROFILE["subject"])
        self.assertEqual(p["semester"],"4")
    def test_unlabeled_header_requires_review(self):
        text="Example University\nProgram: B.Tech\nSemester: 3\nData Structures and Algorithms\nQuestion Paper - Winter 2025\n2023 Pattern\nMaximum Marks: 60"
        p=classify(text,"file.pdf")
        self.assertEqual(p["subject"],"Data Structures and Algorithms")
        self.assertEqual(p["pattern"],"2023 Pattern")
        self.assertEqual(p["year"],"2025")
        self.assertFalse(Catalog.ready(p|{"error":"","hash":"demo","confirmed":0}))
    def test_clean_component(self):
        self.assertNotIn("/",safe_component("../x"))
        self.assertEqual(safe_component("CON"),"_CON")
        self.assertNotEqual(safe_component(".."),"..")
    def test_recursive_and_multi_roots(self):
        self.create(name="nested/another.PDF")
        self.create(name="one.pdf")
        folder2=self.root/"input2"
        pdf(folder2/"other.pdf",SAMPLE.format(year=2024))
        pdf(self.out/"ignore.pdf",SAMPLE.format(year=2025))
        r=self.db.scan([self.src,self.src/"nested",folder2],self.out,ocr=False)
        self.assertEqual(r["scanned"],3)
        self.assertEqual(len(self.db.all()),3)
    def test_review_preserved(self):
        path=self.create(); self.scan()
        p=self.db.all()[0]
        self.db.edit(p["id"],p|{"subject":"Verified Statistics"},True)
        self.scan()
        p=self.db.all()[0]
        self.assertEqual(p["subject"],"Verified Statistics")
        self.assertTrue(p["confirmed"])
        # A changed PDF resets verification.
        path.unlink(); self.create(2024); self.scan()
        self.assertFalse(self.db.all()[0]["confirmed"])
    def test_move_undo_and_reopen(self):
        source=self.create(); expected=sha256(source); self.scan(); p=self.db.all()[0]
        self.assertTrue(self.db.ready(p))
        plan=self.db.plan([p["id"]],self.out)
        count,fail=self.db.move(plan)
        self.assertEqual((count,fail),(1,[]))
        self.assertFalse(source.exists())
        path=Path(self.db.paper(p["id"])["path"])
        self.assertEqual(sha256(path),expected)
        self.assertIn("Semester 4",str(path))
        db=Catalog(self.db.db)
        self.assertTrue(db.paper(p["id"])["moved"])
        batch=db.journal()[0]["batch"]
        self.assertEqual(db.undo_batch(batch),(1,[]))
        self.assertEqual(sha256(source),expected)
        self.assertFalse(path.exists())
        self.assertFalse(db.paper(p["id"])["moved"])
    def test_collision(self):
        self.create(name="one.pdf"); self.create(name="two.pdf"); self.scan()
        plan=self.db.plan([p["id"] for p in self.db.all()],self.out)
        self.assertNotEqual(plan[0][1],plan[1][1])
        self.assertEqual(self.db.move(plan),(2,[]))
        self.assertEqual(len(list(self.out.rglob("*.pdf"))),2)
    def test_existing_target_not_overwritten(self):
        source=self.create(); self.scan()
        p=self.db.all()[0]; plan=self.db.plan([p["id"]],self.out)
        dest=Path(plan[0][1]); dest.parent.mkdir(parents=True); dest.write_bytes(b"existing")
        count,errors=self.db.move(plan)
        self.assertEqual(count,0); self.assertTrue(errors)
        self.assertEqual(dest.read_bytes(),b"existing"); self.assertTrue(source.exists())
    def test_changed_source(self):
        src=self.create(); self.scan(); p=self.db.all()[0]
        plan=self.db.plan([p["id"]],self.out)
        src.unlink(); self.create(year=2024)
        count,errors=self.db.move(plan)
        self.assertEqual(count,0); self.assertTrue(errors); self.assertTrue(src.exists())
        self.assertFalse(Path(plan[0][1]).exists())
    def test_undo_conflict(self):
        src=self.create(); self.scan(); p=self.db.all()[0]; self.db.move(self.db.plan([p["id"]],self.out))
        old=Path(self.db.paper(p["id"])["path"])
        src.write_bytes(b"occupied")
        count,errors=self.db.undo_batch(self.db.journal()[0]["batch"])
        self.assertEqual(count,0); self.assertTrue(errors); self.assertEqual(src.read_bytes(),b"occupied"); self.assertTrue(old.exists())
    def test_interrupted_move_recovery(self):
        src=self.create(); self.scan(); p=self.db.all()[0]; dest=self.db.target(self.out,p)
        dest.parent.mkdir(parents=True)
        j=self.db._entry("test",p,str(src),str(dest),"move")
        shutil.copyfile(src,dest); self.db._status(j,"copied")
        src.unlink()
        reopened=Catalog(self.db.db)
        self.assertEqual(reopened.paper(p["id"])["path"],str(dest))
        self.assertEqual(reopened.journal()[0]["status"],"done")
    def test_ambiguous_recovery_keeps_both(self):
        src=self.create(); self.scan(); p=self.db.all()[0]; dest=self.db.target(self.out,p)
        dest.parent.mkdir(parents=True); j=self.db._entry("test",p,str(src),str(dest),"move")
        shutil.copyfile(src,dest); self.db._status(j,"copied")
        self.db.reconcile()
        self.assertEqual(self.db.journal()[0]["status"],"attention")
        self.assertTrue(src.exists()); self.assertTrue(dest.exists())
        with self.assertRaises(ValueError): self.db.plan([p["id"]],self.out)
    def test_duplicate_detection(self):
        a=self.create(name="a.pdf")
        shutil.copyfile(a,self.src/"same.pdf")
        self.create(name="near.pdf",tag="different binary metadata")
        self.scan(); papers=self.db.all()
        self.assertTrue(all(p["duplicate"] for p in papers))
        self.assertTrue(any("Exact" in p["duplicate"] for p in papers))
        self.assertTrue(any("Near" in p["duplicate"] for p in papers))
    def test_different_years_not_near_duplicates(self):
        self.create(2025,"one.pdf"); self.create(2024,"two.pdf"); self.scan()
        self.assertTrue(all(not p["duplicate"] for p in self.db.all()))
    def test_corrupt_document_and_review_guard(self):
        (self.src/"corrupt.pdf").write_bytes(b"not a pdf")
        pdf(self.src/"notes.pdf","Syllabus\nUnit 1: Fundamentals")
        r=self.scan(); self.assertEqual(r["errors"],1)
        for p in self.db.all():
            self.assertFalse(self.db.ready(p))
            with self.assertRaises(ValueError): self.db.plan([p["id"]],self.out)
    def test_syllabus_and_analysis(self):
        units=parse_syllabus("Unit I: probability distribution; normal distribution\nUnit II: hypothesis testing; regression analysis")
        self.assertEqual(len(units),2)
        self.create(name="one.pdf"); self.create(2024,"two.pdf"); self.scan()
        res=build_analysis(self.db.all(),self.db.profiles())
        self.assertEqual(len(res["questions"]),8)
        self.assertEqual(len(res["clusters"]),4)
        self.assertEqual(res["unknown_marks"],2)
        self.assertEqual(sum(x["marks"] for x in res["units"]),30)
        self.assertIn("Unit 2",{q["unit"] for q in res["questions"]})
        self.assertTrue(all(len({q["paper_hash"] for q in c["items"]})==2 for c in res["clusters"]))
    def test_exports_merge(self):
        a=self.create(name="one.pdf"); b=self.create(2024,"two.pdf"); self.scan(); papers=self.db.all()
        i=self.root/"inventory.xlsx"; analysis=self.root/"analysis.xlsx"; merged=self.root/"merged.pdf"
        inventory(i,papers); analysis_workbook(analysis,build_analysis(papers,self.db.profiles()))
        wb=load_workbook(i,read_only=True); self.assertEqual(wb.active.max_row,3); wb.close()
        wb=load_workbook(analysis,read_only=True); self.assertEqual(len(wb.sheetnames),4); wb.close()
        merge_pdfs([a,b],merged)
        with fitz.open(merged) as doc: self.assertEqual(len(doc),2); self.assertEqual(len(doc.get_toc()),2)
        with self.assertRaises(ValueError): merge_pdfs([a,b],a)
    def test_question_subparts(self):
        qs=extract_questions("Q1. Describe the software architecture. [5]\n(a) Define an operating system. (2 marks)\n(b) Explain the purpose of a scheduler.\nQ2. Describe deadlock prevention. (4)")
        self.assertEqual([q["number"] for q in qs],["1","1a","1b","2"])
        self.assertEqual(qs[1]["marks"],2)
    @unittest.skipUnless(tesseract_path(),"Tesseract not installed")
    def test_ocr_image_only(self):
        digital=self.create()
        path=self.src/"raster.pdf"
        with fitz.open(digital) as src, fitz.open() as raster:
            img=src[0].get_pixmap(matrix=fitz.Matrix(2,2)).tobytes("png")
            page=raster.new_page(width=src[0].rect.width,height=src[0].rect.height)
            page.insert_image(page.rect,stream=img)
            raster.save(path)
        text,count,used,warnings=extract_pdf(path,ocr=True)
        self.assertEqual(count,1)
        self.assertTrue(used)
        self.assertIn("Statistics",text)

if __name__=="__main__": unittest.main()
