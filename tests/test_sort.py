from pathlib import Path, PureWindowsPath
from tempfile import TemporaryDirectory
import shutil
import unittest
from unittest.mock import patch

import pymupdf

from organizer.identify import identify, pair, period, semester
from organizer.files import digest, store_copy, engine, read_paper, component
from organizer.run import Workspace


def pdf(path,text='Question Paper\nMaximum Marks: 60\nQ1. Describe a simple data structure.'):
    path.parent.mkdir(parents=True,exist_ok=True)
    with pymupdf.open() as doc:
        doc.new_page().insert_text((50,60),text)
        doc.save(path)
    return path


class Identification(unittest.TestCase):
    def test_session_and_academic_year(self):
        p = identify(PureWindowsPath(r'D:\Archive\QP 2025-May\Sem-IV\QP_Final-Exam_Statistics(UNI23DSC402)_Semester IV_2024-2025.pdf'),
                      'Academic Year: 2024-2025\nExam date: 19/05/2025\nQuestion Paper\nQ1. Discuss 2019 data.')
        self.assertEqual((p.year,p.session,p.sem,p.subject,p.code,p.reason),
                         ('2025','May','4','Statistics','UNI23DSC402',''))

    def test_unambiguous_semesters(self):
        self.assertEqual(semester('Sem III'), '3')
        self.assertEqual(semester('Sem-I-III-V-VII'), '')
        self.assertEqual(semester('Semester: 12'),'12')

    def test_periods(self):
        self.assertEqual(period('2024-25 & 2025-26'), ('',''))
        self.assertEqual(period('QP 2025 to 2026'), ('',''))
        self.assertEqual(period('2023 Pattern'), ('',''))
        self.assertEqual(period('April 2025'),('2025','Apr'))
        self.assertEqual(period('2025-05-16'),('2025','May'))

    def test_conflict(self):
        p = identify(Path('QP 2024-Dec/Sem-I/Physics QP.pdf'),'Exam date: 18/05/2025')
        self.assertEqual(p.reason,'Exam dates disagree')
        p = identify(Path('QP 2024-Dec/Sem-I/Physics QP Sem III.pdf'))
        self.assertEqual(p.reason,'Semester labels disagree')

    def test_fallback_header(self):
        p = identify(Path('scan001.pdf'),'Question Paper\nSemester VIII\nSubject: Cloud Computing\nFinal Exam - May 2026')
        self.assertEqual((p.subject,p.year,p.sem,p.code,p.reason),('Cloud Computing','2026','8','',''))

    def test_matching_different_sets(self):
        def example(name):
            return identify(Path('Dec 2025/Sem V')/name)
        a,b,k = [example(n) for n in ('QP Networks Set A.pdf','QP Networks Set B.pdf','ANS Networks Set B.pdf')]
        pair([a,b,k])
        self.assertEqual(k.partner,str(b.path))
        unidentified = example('ANS Networks.pdf')
        pair([a,b,unidentified])
        self.assertFalse(unidentified.partner)
        self.assertIn('Several',unidentified.reason)

    def test_local_sibling_beats_shared_copy(self):
        paths = [Path('Dec 2024')/folder/(role+'-Sem-III-IT-Data Structures.pdf')
                 for folder,role in [('Class A','QP'),('Class B','QP'),('Class B','ANS')]]
        a,b,k = map(identify,paths)
        pair([a,b,k])
        self.assertEqual(k.partner,str(b.path))

    def test_unrelated_paper_and_key(self):
        p = identify(Path('May 2025/Engineering Physics QP.pdf'))
        k = identify(Path('May 2024/Engineering Physics AK.pdf'))
        pair([p,k])
        self.assertTrue(k.reason)
        self.assertFalse(k.partner)

    def test_nonpaper(self):
        self.assertEqual(identify(Path('Course Syllabus.pdf')).role,'Other')
        self.assertEqual(identify(Path('QP 2023-Jan/SEM-V/Transactions QP.pdf')).role,'Paper')
        self.assertTrue(identify(Path('untitled.pdf')).reason)


class FileTests(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.home = Path(self.temp.name)
        self.src = self.home/'in'
        self.src.mkdir()
        self.out = self.home/'Sorted'
        self.work = Workspace(self.home/'data')
        self.opts = dict(sources=[str(self.src)],output=str(self.out),ocr=False,
                         fallback=dict(sem='3',branch='IT',exam='ESE'))

    def sort(self):
        self.work.start(self.opts).join(20)
        self.assertEqual(self.work.state['stage'],'complete', self.work.state)
        return self.work.previous

    def test_no_pdfs(self):
        self.work.start(self.opts).join()
        self.assertEqual(self.work.state['stage'],'error')
        self.assertFalse(self.out.exists())

    def test_disallow_parent_destination(self):
        for output in [self.src,self.home]:
            with self.assertRaises(ValueError):
                self.work.start(dict(self.opts,output=str(output)))

    def test_pair_with_collision_repeated_run_and_nested_output(self):
        folder = self.src/'Dec 2025'/'Sem-III'
        q = pdf(folder/'QP-Sem-III-IT-Data Structures.pdf')
        k = pdf(folder/'ANS-Sem-III-IT-Data Structures.pdf','Answer Key\n1. A\n2. C')
        hashes = [digest(q),digest(k)]
        self.out = self.src/'Sorted'
        self.opts.update(output=str(self.out),sources=[str(self.src),str(folder)])
        occupied = self.out/'2025-26'/'Sem 3'/'IT'/'DS'/'ESE'/'QP'/'DS SY PYQ 25-26.pdf'
        occupied.parent.mkdir(parents=True)
        occupied.write_bytes(b'Preserve me')
        r = self.sort()
        self.assertEqual((r['total'],r['copied'],r['paired'],r['failed']),(2,2,1,0))
        copies = [Path(s['output']) for s in r['rows']]
        self.assertEqual(copies[0],occupied.with_name('DS SY PYQ 25-26 (2).pdf'))
        self.assertEqual(copies[1],occupied.parent.parent/'AK'/copies[0].name)
        self.assertEqual([digest(x) for x in copies],hashes)
        self.assertEqual(occupied.read_bytes(),b'Preserve me')
        self.assertEqual([digest(q),digest(k)],hashes)
        self.work = Workspace(self.home/'data')
        self.assertEqual(self.work.previous['copied'],2)
        self.assertEqual(self.sort()['existing'],2)
        self.assertEqual(len(list(self.out.rglob('*.pdf'))),3)

    def test_identical_and_distinct(self):
        name = 'Logic QP 2025.pdf'
        a = pdf(self.src/'A'/name)
        (self.src/'B').mkdir()
        shutil.copyfile(a,self.src/'B'/name)
        pdf(self.src/'C'/name,'Question Paper\nDifferent form')
        r = self.sort()
        self.assertEqual((r['copied'],r['existing']),(2,1))
        self.assertEqual(self.sort()['existing'],3)

    def test_ambiguous_and_broken(self):
        pdf(self.src/'unknown.pdf','Unclear')
        pdf(self.src/'syllabus.pdf','syllabus')
        (self.src/'damaged.pdf').write_bytes(b'broken')
        r = self.sort()
        self.assertEqual((r['copied'],r['review'],r['failed'],r['other']),(0,2,1,1))
        self.assertEqual(list(self.out.iterdir()),[])
        self.assertTrue(all(not row['output'] for row in r['rows']))

    def test_remembers_corrected_title(self):
        src = pdf(self.src/'scan.pdf','Unclear')
        self.sort()
        target = self.work.resolve(dict(index=0,subject='Algorithms',year='2025',sem='4'))
        self.assertEqual(digest(src),digest(Path(target)))
        self.work = Workspace(self.home/'data')
        self.assertEqual(self.sort()['review'],0)
        self.assertEqual(self.work.previous['rows'][0]['output'],target)
        src.unlink()
        pdf(src,'A different document')
        self.assertEqual(self.sort()['review'],1)

    def test_remembers_manual_key(self):
        pdf(self.src/'Calculus QP May 2024.pdf')
        pdf(self.src/'ANS.pdf','Answer Key')
        result = self.sort()
        self.assertEqual(result['review'],1)
        saved = Path(self.work.resolve(dict(index=1,link=0)))
        self.assertEqual(saved,self.out/'2023-24'/'Sem 3'/'IT'/'Calculus'/'ESE'/'AK'/'Calculus SY PYQ 23-24.pdf')
        self.assertEqual(self.sort()['paired'],1)
        self.assertEqual(self.work.previous['rows'][1]['output'],str(saved))

    def test_stop_before_copy(self):
        file = pdf(self.src/'Statistics QP 2024.pdf')
        def stop(*args):
            self.work.cancel.set()
            return read_paper(*args)
        with patch('organizer.run.read_paper',side_effect=stop):
            self.work.start(self.opts).join()
        self.assertEqual(self.work.state['stage'],'cancelled')
        self.assertTrue(file.is_file())
        self.assertFalse(list(self.out.rglob('*.pdf')))

    def test_failed_paper_keeps_key_out_of_wrong_folder(self):
        pdf(self.src/'May 2024'/'Physics QP.pdf')
        pdf(self.src/'May 2024'/'Physics AK.pdf','Answer Key')
        with patch('organizer.run.store_copy',side_effect=OSError('Insufficient space')):
            r = self.sort()
        self.assertEqual((r['failed'],r['paired']),(2,0))
        self.assertEqual(len(list(self.src.rglob('*.pdf'))),2)

    def test_changed_source(self):
        path = pdf(self.src/'Algebra QP 2026.pdf')
        p = read_paper(path,'',lambda **kw:None)
        p.branch,p.sem,p.exam,p.academic = 'IT','3','ESE','2026-27'
        path.write_bytes(b'changed')
        with self.assertRaises(ValueError):
            store_copy(self.out,p)
        self.assertEqual(path.read_bytes(),b'changed')
        self.assertFalse(list(self.out.rglob('*.pdf')))

    def test_windows_names_and_links(self):
        self.assertEqual(component('CON',60),'_CON')
        self.assertNotIn('/',component('../../A:B?',60))
        pdf(self.src/'Math QP 2024.pdf')
        self.out.mkdir()
        try:
            (self.out/'2024-25').symlink_to(self.src,target_is_directory=True)
        except OSError:
            self.skipTest('No permission to create test links')
        self.assertEqual(self.sort()['failed'],1)
        self.assertEqual(len(list(self.src.rglob('*.pdf'))),1)

    @unittest.skipUnless(engine(),'Tesseract is optional')
    def test_ocr(self):
        src = self.src/'scan.pdf'
        with pymupdf.open() as original:
            page = original.new_page()
            page.insert_text((40,70),'Question Paper\nSubject: Mathematics\nSemester III\nWinter 2025\nMaximum Marks: 60',fontsize=22)
            raster = page.get_pixmap()
            with pymupdf.open() as scanned:
                scanned.new_page().insert_image(page.rect,pixmap=raster)
                scanned.save(src)
        p = read_paper(src,engine(),lambda **kw:None)
        self.assertEqual((p.subject,p.year,p.reason),('Mathematics','2025',''))


if __name__=='__main__':
    unittest.main()
