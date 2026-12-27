from pathlib import Path, PureWindowsPath
from tempfile import TemporaryDirectory
from unittest import TestCase

from organizer.archive import academic_range, study_year, short_subject
from organizer.identify import identify
from organizer.run import Workspace
from test_sort import pdf


class AcademicExport(TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        home = Path(tmp.name)
        self.src = home/'Archive'
        self.out = home/'Website'
        self.workspace = Workspace(home/'state')

    def sort(self, **fallback):
        self.workspace.start(dict(sources=[str(self.src)],output=str(self.out),
                                  ocr=False,fallback=fallback)).join(10)
        self.assertEqual(self.workspace.state['stage'],'complete',self.workspace.state)
        return self.workspace.previous

    def test_screenshot_to_exact_nested_paths(self):
        folder = self.src/'Sem III'/'CSE-DS'/'DBMS'
        files = {}
        for exam in ('ESE','RE-ESE'):
            for role in ('QP','AK'):
                old = exam if role=='QP' else exam+'- AK'
                src = pdf(folder/old/'DBMS SY PYQ 21-22.pdf',
                          'Question Paper' if role=='QP' else 'Answer Key')
                target = self.out/'2021-22'/'Sem 3'/'CSE-DS'/'DBMS'/exam/role/src.name
                files[target] = src.read_bytes()
        report = self.sort()
        self.assertEqual((report['copied'],report['paired'],report['review']),(4,2,0),report)
        self.assertEqual({p:p.read_bytes() for p in self.out.rglob('*') if p.is_file()},files)
        self.assertEqual(self.sort()['existing'],4)

    def test_full_subject_and_academic_year_in_header(self):
        q = pdf(self.src/'scan001.pdf','Question Paper\nDepartment: CSE (Data Science)\n'
                'Semester III\nAcademic Year: 2021-2022\nSubject: Database Management Systems\n'
                'End Semester Examination\nExam date: 18/01/2022')
        pdf(self.src/'CSDS'/'Sem III'/'ESE'/'DBMS AK 2021-22.pdf','Answer Key')
        r = self.sort()
        self.assertEqual((r['copied'],r['paired']),(2,1),r)
        saved = self.out/'2021-22'/'Sem 3'/'CSE-DS'/'DBMS'/'ESE'/'QP'/'DBMS SY PYQ 21-22.pdf'
        self.assertEqual(saved.read_bytes(),q.read_bytes())
        self.assertTrue((saved.parent.parent/'AK'/saved.name).exists())

    def test_missing_fields_defaults_and_ignored_documents(self):
        pdf(self.src/'May 2025'/'Database Management Systems QP.pdf')
        pdf(self.src/'Sem 3'/'IT'/'RE-ESE'/'Physics QP May 2025.pdf')
        pdf(self.src/'IT'/'Sem 3'/'MSE'/'Statistics QP May 2025.pdf')
        pdf(self.src/'Syllabus.pdf','Course syllabus')
        pdf(self.src/'file.pdf','Unknown document')
        r = self.sort(sem='4',branch='CSE-DS',exam='ESE',academic='2023-24')
        self.assertEqual((r['copied'],r['other'],r['review']),(2,2,1),r)
        self.assertTrue((self.out/'2024-25/Sem 4/CSE-DS/DBMS/ESE/QP/DBMS SY PYQ 24-25.pdf').exists())
        self.assertTrue((self.out/'2024-25/Sem 3/IT/Physics/RE-ESE/QP/Physics SY PYQ 24-25.pdf').exists())
        self.assertEqual(list(self.out.iterdir()),[self.out/'2024-25'])

    def test_no_cross_branch_or_cross_exam_match(self):
        pdf(self.src/'2021-22/Sem 3/CSE-DS/ESE/DBMS QP.pdf')
        for folder in ('2021-22/Sem 3/IT/ESE','2021-22/Sem 3/CSE-DS/RE-ESE',
                       '2022-23/Sem 3/CSE-DS/ESE'):
            pdf(self.src/folder/'DBMS AK.pdf','Answer Key')
        r = self.sort()
        self.assertEqual((r['paired'],r['copied'],r['review']),(0,1,3),r)
        self.assertFalse(list(self.out.rglob('AK')))

    def test_review_and_replay(self):
        pdf(self.src/'DBMS SY PYQ 21-22.pdf')
        row = self.sort()['rows'][0]
        self.assertFalse(row['output'])
        self.assertEqual(row['academic'],'2021-22')
        with self.assertRaises(ValueError):
            self.workspace.resolve(dict(index=0,subject='DBMS',branch='IT',academic='2021-23',
                                        sem='4',exam='ESE'))
        saved = self.workspace.resolve(dict(index=0,subject='DBMS',branch='IT',academic='2021-22',
                                            sem='4',exam='RE-ESE'))
        self.assertEqual(Path(saved),self.out/'2021-22/Sem 4/IT/DBMS/RE-ESE/QP/DBMS SY PYQ 21-22.pdf')
        self.assertEqual(self.sort()['existing'],1)

    def test_year_formats(self):
        for text in ('2021-2022','AY 2021–22','SY PYQ 21-22','2021/22','ESE-2021-22'):
            self.assertEqual(academic_range(text),'2021-22',text)
        for text in ('2021-23','Batch 2021-22','2024-05-06','Date: 11/12/2024'):
            self.assertFalse(academic_range(text),text)
        self.assertEqual([study_year(str(i)) for i in range(1,9)],
                         ['FY','FY','SY','SY','TY','TY','LY','LY'])
        self.assertEqual(short_subject('Data Base Management System'),'DBMS')
        self.assertEqual(short_subject('Operating Systems'),'OS')

    def test_windows_answer_key_filename(self):
        item = identify(PureWindowsPath(r'D:\May 2024\Sem IV\RE-ESE\2.Answer Key PCCS4030T System Fundamentals CSDS.pdf'))
        self.assertEqual((item.subject,item.academic,item.branch,item.role,item.exam),
                         ('System Fundamentals','2023-24','CSE-DS','Answer key','RE-ESE'))
