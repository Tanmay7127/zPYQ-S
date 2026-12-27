"""Regression coverage for dated archive layouts and abbreviated answer-key labels."""
import unittest

from pyq_vault.engine import (
    ANSWER_KEY, QUESTION_PAPER, UNKNOWN, archive_period, classify,
    normalized_pair_stem, pair_evidence,
)
from pyq_vault.store import Catalog

ROOT=r"D:\Archive\QP 2025 to 2026\QP 2025-Dec-BTech-Sem-I-III-V-VII\CSE-Sem-I-III-V-VII-Dec 2025\Sem-III"
TITLE="Data Structures(DJS23CSPC301)_Semester III_2024-2025.pdf"
PAPER="QP_Final-Exam_"+TITLE
KEY="ANS_Final-Exam_"+TITLE

def doc(name, text="University: Example University\nProgramme: B.Tech\nSemester: III\nAcademic Year: 2024-2025\n2023 Pattern\nFinal Exam\nMaximum Marks: 60\nQ1. Describe a stack."):
    path=ROOT+"\\"+name
    return classify(text,path)|{"error":"","hash":"sample","confirmed":0,"path":path,"original_path":path}

class ArchiveTests(unittest.TestCase):
    def test_cohort_not_exam_year(self):
        p=doc(PAPER)
        self.assertEqual((p["year"],p["session"]),("2025","December"))
        self.assertEqual((p["subject"],p["code"],p["semester"],p["exam"]),("Data Structures","DJS23CSPC301","3","End Sem"))
        self.assertEqual(p["document_type"],QUESTION_PAPER)
        self.assertTrue(Catalog.ready(p))

    def test_key_prefix_and_matching_name(self):
        p=doc(PAPER); k=doc(KEY,"Answer solutions\n1. B")
        self.assertEqual(k["document_type"],ANSWER_KEY)
        self.assertEqual(normalized_pair_stem(p["path"]),normalized_pair_stem(k["path"]))
        self.assertTrue(pair_evidence(k,p)[0])
        self.assertIn("matching filename",pair_evidence(k,p)[2])

    def test_actual_date_conflict(self):
        p=doc(PAPER,"Exam Date: 15/11/2024\nMaximum Marks: 50")
        self.assertFalse(Catalog.ready(p))
        self.assertEqual(Catalog.review_reason(p),"Conflicting years")

    def test_nearest_specific_folder(self):
        p=classify("QP\nAcademic Year: 2024-2025",r"D:\Archive\QP 2024-Dec-MTech-Sem-I-III-Jan 2025\M.Tech-Sem-I-Jan 2025\QP Physics.pdf")
        self.assertEqual((p["year"],p["session"],p["semester"]),("2025","January","1"))

    def test_ambiguous_sitting_retains_review(self):
        p=classify("Question Paper\nSubject: Physics",r"D:\Archive\QP 2022-Jun-Jul\Physics QP.pdf")
        self.assertEqual(p["year"],"2022")
        self.assertEqual(p["session"],UNKNOWN)
        self.assertFalse(Catalog.ready(p|{"hash":"x","confirmed":0,"error":""}))

    def test_midterm_code_set_conflicts_not_paired(self):
        p=doc(PAPER); k=doc(KEY,"ANS\nSet B")
        p["paper_set"]="A"
        self.assertIsNone(pair_evidence(k,p))
        p["paper_set"]="B"; k["code"]="OTHER42"
        self.assertIsNone(pair_evidence(k,p))

    def test_no_false_ak_or_ans_substrings(self):
        for name in ("QP-Sem-III-CSE-Transactions.pdf","QP-Sem-III-CSE-Banking.pdf"):
            self.assertEqual(doc(name)["document_type"],QUESTION_PAPER)

    def test_archive_list_not_first_semester(self):
        p=classify("Question Paper\nSubject: Physics",r"D:\Archive\QP 2024-Dec-Sem-I-III-V-VII\Physics QP.pdf")
        self.assertEqual(p["semester"],UNKNOWN)

if __name__=="__main__": unittest.main()
