"""Regression tests for v1.1 answer-key matching, safe organization and migration."""
import shutil
import tempfile
import unittest
from pathlib import Path
from pyq_vault.engine import (
    ANSWER_KEY, QUESTION_PAPER, OTHER, classify, build_analysis, answer_destination, sha256,
)
from pyq_vault.store import Catalog
from test_vault import SAMPLE, PROFILE, pdf


def key_text(year=2025, paper_set="", extra=""):
    head=SAMPLE.format(year=year).split("Maximum Marks:")[0]
    return head + (f"Set {paper_set}\n" if paper_set else "") + "Official Answer Key\nQ1. Answer: hypothesis testing\nQ2. Answer: probability distribution\nQ3. Answer: regression analysis\n"+extra


def paper_text(year=2025,paper_set=""):
    return (f"Set {paper_set}\n" if paper_set else "")+SAMPLE.format(year=year)


class AnswerKeyTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.root=Path(self.tmp.name)
        self.src=self.root/"input"; self.src.mkdir()
        self.out=self.root/"vault"
        self.db=Catalog(self.root/"db.sqlite")
        self.db.save_profile(PROFILE)

    def tearDown(self):
        self.tmp.cleanup()

    def scan(self):
        self.db.scan([self.src],self.out,ocr=False)
        return {Path(p["path"]).name:p for p in self.db.all()}

    def pair(self):
        qp=pdf(self.src/"unnamed.pdf",paper_text())
        ak=pdf(self.src/"scan.pdf",key_text())
        rows=self.scan()
        return qp,ak,rows[qp.name],rows[ak.name]

    def test_document_detection_and_set(self):
        self.assertEqual(classify(key_text(paper_set="B"),"scan.pdf")["document_type"],ANSWER_KEY)
        self.assertEqual(classify(key_text(paper_set="B"),"scan.pdf")["paper_set"],"B")
        self.assertEqual(classify("1. B\n2. C","DS401_2025_answer-key.pdf")["document_type"],ANSWER_KEY)
        self.assertEqual(classify("Subject: Statistics\nStatistics 2025 - Model Solutions\n1. B","unknown.pdf")["document_type"],ANSWER_KEY)
        self.assertEqual(classify(paper_text()+"Refer to the answer key after the examination.\n","paper.pdf")["document_type"],QUESTION_PAPER)
        self.assertEqual(classify("Syllabus\nUnit 1: Regression","syllabus.pdf")["document_type"],OTHER)

    def test_automatic_pair_and_move_undo(self):
        qp,ak,q,k=self.pair()
        self.assertEqual(k["paired_paper_id"],q["id"])
        self.assertTrue(self.db.ready(k))
        hashes={q["id"]:sha256(qp),k["id"]:sha256(ak)}
        plan=self.db.plan([q["id"]],self.out)
        self.assertEqual([p["id"] for p,_ in plan],[q["id"],k["id"]])
        qtarget,ktarget=map(lambda x:Path(x[1]),plan)
        self.assertEqual(ktarget,answer_destination(qtarget))
        self.assertIn("Question Paper",qtarget.name)
        self.assertIn("Answer Key",ktarget.name)
        self.assertEqual(self.db.move(plan),(2,[]))
        self.assertEqual(sha256(qtarget),hashes[q["id"]])
        self.assertEqual(sha256(ktarget),hashes[k["id"]])
        self.assertFalse(qp.exists()); self.assertFalse(ak.exists())
        reopened=Catalog(self.db.db)
        self.assertEqual(reopened.answer_keys(q["id"])[0]["id"],k["id"])
        self.assertEqual(reopened.undo_batch(reopened.journal()[0]["batch"]),(2,[]))
        self.assertTrue(qp.exists()); self.assertTrue(ak.exists())
        self.assertFalse(qtarget.exists()); self.assertFalse(ktarget.exists())

    def test_key_only_selects_question_paper_and_uses_real_collision_name(self):
        qp,ak,q,k=self.pair()
        collision=self.db.target(self.out,q); collision.parent.mkdir(parents=True); collision.write_bytes(b"existing")
        plan=self.db.plan([k["id"]],self.out)
        self.assertEqual([p["id"] for p,_ in plan],[q["id"],k["id"]])
        qtarget,ktarget=map(lambda x:Path(x[1]),plan)
        self.assertNotEqual(qtarget,collision)
        self.assertEqual(ktarget,answer_destination(qtarget))
        self.assertEqual(self.db.move(plan),(2,[]))
        self.assertEqual(collision.read_bytes(),b"existing")

    def test_key_added_after_paper_is_organized(self):
        pdf(self.src/"question.pdf",paper_text())
        q=self.scan()["question.pdf"]
        self.assertEqual(self.db.move(self.db.plan([q["id"]],self.out)),(1,[]))
        pdf(self.src/"answer.pdf",key_text())
        k=self.scan()["answer.pdf"]
        q=self.db.paper(q["id"])
        self.assertEqual(k["paired_paper_id"],q["id"])
        plan=self.db.plan([q["id"]],self.out)
        self.assertEqual(len(plan),1)
        self.assertEqual(Path(plan[0][1]),answer_destination(q["path"]))
        self.assertEqual(self.db.move(plan),(1,[]))

    def test_sets_years_and_unknown_set_are_not_confused(self):
        for year,s in ((2025,"A"),(2025,"B"),(2024,"B")):
            pdf(self.src/f"paper_{year}_{s}.pdf",paper_text(year,s))
        pdf(self.src/"key_B.pdf",key_text(2025,"B"))
        pdf(self.src/"key_unknown.pdf",key_text(2025,extra="Different version"))
        rows=self.scan()
        self.assertEqual(rows["key_B.pdf"]["paired_paper_id"],rows["paper_2025_B.pdf"]["id"])
        self.assertIsNone(rows["key_unknown.pdf"]["paired_paper_id"])
        self.assertIn("review",rows["key_unknown.pdf"]["pair_note"].lower())

    def test_ambiguous_manual_hold_and_restore_auto(self):
        pdf(self.src/"first.pdf",paper_text(),tag="version1")
        pdf(self.src/"second.pdf",paper_text(),tag="version2")
        pdf(self.src/"key.pdf",key_text())
        rows=self.scan(); k=rows["key.pdf"]; q=rows["second.pdf"]
        self.assertIsNone(k["paired_paper_id"])
        with self.assertRaises(ValueError): self.db.plan([k["id"]],self.out)
        self.db.set_pair(k["id"],q["id"])
        self.assertEqual(self.db.paper(k["id"])["paired_paper_id"],q["id"])
        self.assertIn("Manually",self.db.paper(k["id"])["pair_note"])
        self.assertEqual(Catalog(self.db.db).paper(k["id"])["paired_paper_id"],q["id"])
        self.db.set_pair(k["id"],mode="unpaired")
        self.scan()
        self.assertIsNone(self.db.paper(k["id"])["paired_paper_id"])
        self.db.set_pair(k["id"],mode="auto")
        self.assertIsNone(self.db.paper(k["id"])["paired_paper_id"])

    def test_filename_match_with_sparse_key(self):
        pdf(self.src/"DS401_2025_Winter_question_paper.pdf",paper_text())
        pdf(self.src/"DS401_2025_Winter_answer_key.pdf","Answer Key\n1. B\n2. D")
        rows=self.scan(); k=rows["DS401_2025_Winter_answer_key.pdf"]; q=rows["DS401_2025_Winter_question_paper.pdf"]
        self.assertEqual(k["paired_paper_id"],q["id"])
        self.assertIn("filename",k["pair_note"])

    def test_question_text_disambiguates_same_exam_metadata(self):
        first=paper_text().split("Q1.")[0]+"Q1. Explain hypothesis testing under a significance level using population samples. [5]\nQ2. Describe normal distribution parameters and standard deviation with probability density. [5]\nQ3. Discuss regression coefficients and residual errors in linear models. [5]"
        pdf(self.src/"first.pdf",first)
        second=paper_text().split("Q1.")[0]+"Q1. Describe the binomial theorem and its applications. [5]\nQ2. Explain sampling methods for population surveys. [5]\nQ3. Discuss correlation coefficients for ranked data. [5]"
        pdf(self.src/"second.pdf",second)
        key=first.replace("Maximum Marks: 60","Answer Key")
        pdf(self.src/"solution.pdf",key)
        rows=self.scan()
        k=rows["solution.pdf"]; q=rows["first.pdf"]
        self.assertEqual(k["paired_paper_id"],q["id"])
        self.assertIn("matching question texts",k["pair_note"])
        self.assertFalse(k["duplicate"],"Question paper and key should not be near-duplicates.")

    def test_organized_partner_outside_new_library_is_not_relocated(self):
        pdf(self.src/"question.pdf",paper_text())
        q=self.scan()["question.pdf"]
        self.db.move(self.db.plan([q["id"]],self.out))
        pdf(self.src/"key.pdf",key_text())
        k=self.scan()["key.pdf"]
        with self.assertRaisesRegex(ValueError,"selected destination"):
            self.db.plan([k["id"]],self.root/"different_vault")
        self.assertTrue((self.src/"key.pdf").exists())

    def test_missing_partner_failed_move_keeps_answer_key(self):
        qp,ak,q,k=self.pair()
        plan=self.db.plan([q["id"]],self.out)
        qp.unlink(); pdf(qp,paper_text(2024))
        count,errors=self.db.move(plan)
        self.assertEqual(count,0); self.assertEqual(len(errors),2)
        self.assertTrue(qp.exists()); self.assertTrue(ak.exists())
        self.assertFalse(Path(plan[1][1]).exists())

    def test_duplicate_keys_require_explicit_selection(self):
        qp,ak,q,k=self.pair()
        shutil.copyfile(ak,self.src/"copy.pdf")
        rows=self.scan(); k=rows["scan.pdf"]; copy=rows["copy.pdf"]
        self.assertTrue(k["duplicate"]); self.assertTrue(copy["duplicate"])
        plan=self.db.plan([q["id"]],self.out)
        self.assertEqual(len(plan),1)
        plan=self.db.plan([q["id"],k["id"],copy["id"]],self.out)
        self.assertEqual(len(plan),3)
        self.assertEqual(len({target for _,target in plan}),3)
        self.assertEqual(self.db.move(plan),(3,[]))

    def test_analysis_excludes_keys_even_when_verified(self):
        qp,ak,q,k=self.pair()
        self.db.edit(k["id"],k,True)
        results=build_analysis(self.db.all(),self.db.profiles())
        self.assertEqual(len(results["questions"]),4)
        self.assertTrue(all(x["paper_id"]==q["id"] for x in results["questions"]))
        self.assertEqual(results["clusters"],[])

    def test_manual_type_override_and_replacement(self):
        qp,ak,q,k=self.pair()
        self.db.edit(k["id"],{"document_type":OTHER},True)
        self.scan()
        self.assertEqual(self.db.paper(k["id"])["document_type"],OTHER)
        self.db.edit(k["id"],{"document_type":ANSWER_KEY},True)
        self.db.set_pair(k["id"],q["id"])
        qp.unlink(); pdf(qp,paper_text(2024))
        self.scan()
        k=self.db.paper(k["id"])
        self.assertIsNone(k["paired_paper_id"])
        self.assertFalse(self.db.ready(k))
        self.assertIn("unavailable",k["pair_note"])

    def test_v1_catalog_upgrade_preserves_metadata_and_paths(self):
        qp,ak,q,k=self.pair()
        self.db.edit(q["id"],{"subject":"Verified Statistics"},True)
        with self.db.connect() as cx:
            for column in ("paper_set","document_type","type_locked","original_path","paired_paper_id","pair_mode","pair_note"):
                cx.execute("ALTER TABLE papers DROP COLUMN "+column)
        upgraded=Catalog(self.db.db)
        self.assertEqual(upgraded.paper(q["id"])["subject"],"Verified Statistics")
        self.assertTrue(upgraded.paper(q["id"])["confirmed"])
        self.assertEqual(upgraded.paper(k["id"])["document_type"],ANSWER_KEY)
        self.assertEqual(upgraded.paper(q["id"])["path"],str(qp))
        self.assertTrue(qp.exists()); self.assertTrue(ak.exists())


if __name__=="__main__": unittest.main()
