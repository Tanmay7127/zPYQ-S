"""Interpret exam archives without assuming a particular university."""
from __future__ import annotations

import calendar
from collections import defaultdict
from dataclasses import dataclass
from datetime import date
from pathlib import Path, PurePath
import re
import unicodedata

from .archive import (academic_range, academic_year, branch_from, exam_from,
                      BRANCH_RE, EXAM_RE, YEAR_LABEL, short_subject)

def words(s):
    return ' '.join(re.findall(r'[^\W_]+', unicodedata.normalize('NFKC', s).casefold()))

def compact(s):
    return words(s).replace(' ', '')

def clean(s):
    s = re.sub(r'\(\s*\)', '', s).strip(' _.,-–—:[]')
    if s.endswith(')') and '(' not in s:
        s = s.rstrip(' )')
    return ' '.join(s.split())

MONTHS = {x.casefold():i for names in (calendar.month_name, calendar.month_abbr)
          for i,x in enumerate(names) if i}
MONTHS['sept'] = 9
MONTH = r'(?:' + '|'.join(sorted(MONTHS, key=len, reverse=True)) + r')'
YR = r'(?:19[89]\d|20\d\d)'
RANGES = re.compile(r'(?<!\d)(?:'+YR+r'|\d\d)\s*(?:[-–—/]|\bto\b)\s*(?:'+YR+r'|\d\d)(?!\d)', re.I)
ROMANS = 'I II III IV V VI VII VIII IX X XI XII'.split()
SEM_NUM = r'(?:[1-9]|1[012]|[ivx]{1,4})'
SEM = re.compile(r'\bsem(?:ester)?\s*[:. -]*0?('+SEM_NUM+r')\b',re.I)
KEY = re.compile(r'\b(?:ans(?:wer)?[ -]+keys?|ans|ak|model[ -]+answers?|marking[ -]+scheme|solutions?|answers|solved[ -]+paper|answer[ -]+scheme)\b',re.I)
QP = re.compile(r'\b(?:q[ -]?p|question[ -]+papers?|pyqs?)\b',re.I)
CODE = re.compile(r'\b(?!img\d|doc\d|file\d|scan\d|page\d|paper\d|ay\d|qp\d|ans\d)(?:[a-z]{2,7}\d{2}[a-z]{1,9}\d[a-z0-9]{1,7}|(?!sem|set|jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]{2,6}\d{3,4}[a-z]?)\b',re.I)
BRANCH = r'(?:all (?:branches|programs|programmes)|computer engineering|mechanical engineering|cse[- ]?ds|cseicb|cse|aids|alds|aiml|comps?|com|it|ds|extc|elex|mech|chem|biomed|prod|iot|oe|ile|pe|final|b\.?tech|m\.?tech)'
SET = re.compile(r'\b(?:set|booklet)\s*[: -]*([a-z]|\d{1,3})\b',re.I)
NONPAPER = re.compile(r'\b(?:syllabus|timetable|time table|lecture notes|lab manual|assignments?|academic calendar)\b',re.I)

@dataclass
class Paper:
    path: Path
    digest: str = ''
    role: str = 'Paper'
    subject: str = ''
    sem: str = ''
    year: str = ''
    session: str = ''
    exam: str = ''
    code: str = ''
    variant: str = ''
    reason: str = ''
    partner: str = ''
    problem: str = ''
    branch: str = ''
    academic: str = ''

    @property
    def period(self):
        return ' '.join(filter(None,[self.year,self.session,self.exam,
                                     'Set '+self.variant if self.variant else '']))

def period(s):
    """Return the year and optional session. Never pick an endpoint of a cohort."""
    s = s.casefold().replace('_',' ')
    iso = re.search(r'\b('+YR+r')-(\d\d)-(\d\d)\b',s)
    if iso:
        try:
            day = date.fromisoformat(iso[0])
            return iso[1],calendar.month_abbr[day.month]
        except ValueError:
            return '', ''
    d = re.search(r'\b(?:date|dated)\s*[: -]*([0-3]?\d)[./-]([01]?\d)[./-]('+YR+r')\b',s)
    if d:
        try:
            actual = date(int(d[3]),int(d[2]),int(d[1]))
            return d[3],calendar.month_abbr[actual.month]
        except ValueError:
            return '', ''
    s = RANGES.sub(' ',s)
    s = re.sub(r'\b(?:batch|pattern|scheme|academic year|ay|regulation)\s*[: -]*'+YR+r'\b|\b'+YR+r'\s+(?:pattern|scheme)\b',' ',s)
    years = set(re.findall(r'(?<!\d)'+YR+r'(?!\d)',s))
    if len(years)!=1:
        return '', ''
    months = {v[0] for v in re.finditer(r'(?<![a-z])'+MONTH+r'(?![a-z])',s)}
    seasons = set(re.findall(r'\b(?:winter|summer|spring|autumn|fall|monsoon)\b',s))
    session = ''
    if len(months)==1:
        session = calendar.month_abbr[MONTHS[months.pop()]]
    elif not months and len(seasons)==1:
        session = seasons.pop().title()
    return years.pop(),session

def semester(s):
    flat = s.replace('_',' ')
    match = SEM.search(flat)
    if not match or re.match(r'\s*[-/,& ]+\s*'+SEM_NUM+r'\b',flat[match.end():],re.I):
        return ''
    n = match[1].upper()
    if n in ROMANS:
        return str(ROMANS.index(n)+1)
    return n if n.isdigit() else ''

def usable(title):
    return (2 <= len(title) <= 100 and sum(c.isalpha() for c in title)>=2 and
            not re.search(r'\b(?:marks?|attempt|instructions?|university|college|exam(?:ination)?|duration|academic|question|choose|time allowed|scan|unknown|document|untitled|img|file|sem(?:ester)?|syllabus|branch|pdf|batch)\b|\d{4}', title,re.I)
            and not re.fullmatch(r'(?:'+BRANCH+r'|[ivx]+|(?:scan|img|file|doc)\d*)', title,re.I))

def title_from_name(stem):
    s = re.sub(r'\s*\(\d+\)\s*$','',stem).replace('_',' ').replace('–','-').replace('—','-')
    s = re.sub(r'^\s*\d+[.)]\s*','',s)
    s = EXAM_RE.sub(' ',YEAR_LABEL.sub(' ',s))
    s = re.sub(r'\b(?:branch|dept|department|program(?:me)?)\s*[:=-]?\s*',' ',s,flags=re.I)
    s = re.sub(r'\b(?:academic year|a\.?y\.?)\s*[:=-]?\s*(?=\d)',' ',s,flags=re.I)
    s = re.sub(r'\b(?:re[ -]*exam(?:ination)?|supplementary|repeater|backlog|atkt)\b',' ',s,flags=re.I)
    s = re.sub(r'\s*\(\s*'+CODE.pattern+r'\s*\)', ' ',s,flags=re.I)
    s = CODE.sub(' ',s)
    s = re.sub(r'\b'+YR+r'-\d\d-\d\d\b',' ',s)
    s = SET.sub(' ',s)
    s = re.sub(r'\b(?:final|re|regular|mid|end|internal|supplementary)[ -]*(?:exam(?:ination)?|term|sem(?:ester)?)\b|\b(?:atkt|backlog|exam(?:ination)?|ese|mse|regular|retest)\b',' ',s,flags=re.I)
    s = re.sub(r'\b(?:a\.?y\.?\s*)?(?:'+YR+r'|\d\d)\s*(?:-|to)\s*(?:'+YR+r'|\d\d)\b',' ',s,flags=re.I)
    s = re.sub(r'\b(?:'+MONTH+r'|summer|winter|spring|fall|monsoon|autumn)\s*'+YR+r'\b|\b(?:'+YR+r'|'+MONTH+r'|summer|winter|spring|fall|monsoon|autumn|\d+\s*marks?)\b',' ',s,flags=re.I)
    # Remove archive tags only when a meaningful subject remains.
    s = clean(s)
    reduced = clean(BRANCH_RE.sub(' ',s))
    if reduced and (SEM.search(s) or QP.search(s) or KEY.search(s)) and usable(
            clean(SEM.sub(' ',KEY.sub(' ',QP.sub(' ',reduced))))):
        s = reduced
    # Trailing QP/AK often introduces branch and cohort labels.
    label = QP.search(s) or KEY.search(s)
    if label and usable(clean(s[:label.start()])) and not SEM.search(s[:label.start()]):
        s = s[:label.start()]
    s = KEY.sub(' ',QP.sub(' ',s))
    s = re.sub(r'\b(?:esre|subjective(?:qp)?)\b',' ',s,flags=re.I)
    sem = SEM.search(s)
    if sem:
        before,after = clean(s[:sem.start()]), clean(s[sem.end():])
        prefix = re.sub(r'^(?:'+BRANCH+r'(?:[ -]+|$))+','',before,flags=re.I)
        s = before if usable(prefix) else after
        s = re.sub(r',\s*m\.?tech.*$', '',s,flags=re.I)
    s = clean(s)
    s = re.sub(r'^(?:'+BRANCH+r'[ -]+)+', '',s,flags=re.I)
    s = re.sub(r'^(?:subject|sub)\s*[-: ]+', '',s,flags=re.I)
    s = re.sub(r'(?:[ -]+'+BRANCH+r')+$','',s,flags=re.I)
    s = clean(re.sub(r'\s*[- ]+\s*',' ',s))
    return s if usable(s) else ''

def identify(path: PurePath, text: str='') -> Paper:
    raw = path.stem.replace('_',' ')
    filename = words(raw)
    folders = [f.name for f in list(path.parents)[:8] if f.name]
    meta = Paper(path)
    # Ignore dates/terms from the questions and most instructions.
    header = re.split(r'(?im)^\s*(?:q(?:uestion)?\s*\.?\s*\d+\b|\d+[.)]\s)',text[:3500])[0]
    lines = [x.strip() for x in header.splitlines() if x.strip()][:30]
    key_heading = any(re.match(r'^(?:(?:final|official|provisional|model|revised) )*(?:answer key|model answers?|marking scheme|solutions?$)\b',words(x)) for x in lines)
    # Folder labels are authoritative for archives where QP and AK share a PYQ name.
    folder_role = next((words(f) for f in folders[:3] if re.fullmatch(
        r'(?:(?:re ?)?ese )?(?:qp|question papers?|ak|answer keys?|ans)',words(f))), '')
    key_folder = bool(KEY.search(folder_role))
    key_named = bool(KEY.search(filename)) or key_folder
    paper_named = bool(QP.search(filename) or re.search(r'\bsubjectiveqp\b',filename))
    if (NONPAPER.search(filename) or any(NONPAPER.match(words(l)) for l in lines[:3])) and not (key_named or paper_named or key_heading):
        meta.role = 'Other'
        meta.reason = 'Supporting document'
        return meta
    if key_named or key_heading:
        meta.role = 'Answer key'
    if (key_named or key_heading) and paper_named and re.search(r'\b(?:qp|question paper)\b',filename):
        meta.reason = 'Both paper and answer key labels'
    meta.branch = branch_from(raw,folders,lines)
    named_sem = semester(raw)
    stored_sem = next((semester(f) for f in folders if semester(f)), '')
    meta.sem = named_sem or stored_sem or semester(header)
    if named_sem and stored_sem and named_sem!=stored_sem:
        meta.reason = meta.reason or 'Semester labels disagree'
    dated = [period(f) for f in folders]
    folder_date = next((v for v in dated if v[1]), ('',''))
    named_date = period(raw)
    printed = [period(l) for l in lines if re.search(r'\b(?:exam(?:ination)?|date|session|year|winter|summer|'+MONTH+r')\b',l,re.I)]
    printed_date = next((v for v in printed if v[1]),('',''))
    precise = [v for v in (folder_date,named_date,printed_date) if v[1]]
    if precise:
        meta.year,meta.session = precise[0]
        if (len({v[0] for v in precise})>1 or
                len({v[1] for v in precise if v[1] in calendar.month_abbr})>1):
            meta.reason = 'Exam dates disagree'
    else:
        meta.year = next((v[0] for v in [named_date,*printed,*dated] if v[0]),'')
    labelled = [l for l in lines if re.search(r'\b(?:academic (?:year|session)|a\.?y\.?|session|exam(?:ination)?)\b',l,re.I)]
    cycles = {v for source in [*labelled,raw,*folders] if (v:=academic_range(source))}
    if len(cycles)==1:
        meta.academic = cycles.pop()
        if meta.year and int(meta.year) not in (int(meta.academic[:4]),int(meta.academic[:4])+1):
            meta.reason = meta.reason or 'Academic year and exam year disagree'
    elif len(cycles)>1:
        meta.reason = meta.reason or 'Academic years disagree'
    header_exam = exam_from(lines)
    path_exam = exam_from([raw]) or next((kind for f in folders[:5] if (kind:=exam_from([f]))),'')
    meta.exam = header_exam or path_exam
    if header_exam and path_exam and header_exam != path_exam:
        # A generic end-semester heading is also printed on repeat papers.
        if {header_exam,path_exam} == {'ESE','RE-ESE'}:
            meta.exam = 'RE-ESE'
        else:
            meta.reason = meta.reason or 'Exam types disagree'
    meta.academic = academic_year(meta)
    variant = SET.search(raw) or SET.search(header)
    meta.variant = variant[1].upper() if variant else ''
    code = CODE.search(raw) or CODE.search(header)
    meta.code = code[0].upper() if code else ''
    explicit = ''
    for line in lines:
        name = re.match(r'^(?:subject|course|paper|sub\.?)(?: title| name)?\s*[:–—=-]\s*(.+)',line,re.I)
        if name:
            value = re.split(r'\s+(?:time|date|code|sem(?:ester)?|marks|max\.? marks)\s*[:=-]',name[1],flags=re.I)[0]
            value = clean(CODE.sub(' ',value))
            if usable(value):
                explicit = value
                break
    named = title_from_name(raw)
    meta.subject = named if named and (key_named or paper_named) else explicit or named
    if explicit and named and compact(named)==compact(short_subject(explicit)):
        meta.subject = explicit
    if (folder_role or meta.exam) and not meta.subject and folders and (exam_from([folders[0]]) or folder_role):
        for f in folders:
            if exam_from([f]) or KEY.search(words(f)) or QP.search(words(f)):
                continue
            if (usable(f) and not branch_from(f,[],[]) and not semester(f) and not YEAR_LABEL.fullmatch(f)
                    and not re.search(r'\b(?:archive|input|folders?|files|downloads|scans|papers|pdfs)\b',f,re.I)):
                meta.subject = f
            break
    if not meta.subject and not meta.code and (key_named or paper_named) and folders:
        title = clean(folders[0])
        if usable(title) and not re.search(r'\b(?:pyqs?|qp|papers?|documents|downloads|input|scans?|archive|sorted|files|misc|untitled|exams?|old|new|college|keys?|answers?|pdfs?)\b',title,re.I):
            if len(title.split())>=2 and compact(title) in compact(header):
                meta.subject = title
    is_exam = (folder_role or meta.exam or paper_named or key_named or key_heading or
               bool(re.search(r'\b(?:question paper|exam(?:ination)?|maximum marks|total marks|answer any|attempt any)\b',header,re.I))
               or bool(re.search(r'\b(?:qp|pyqs?|re ?exam)\b',words(' '.join(folders))) and meta.sem and folder_date[0]))
    if not is_exam and not (explicit and (meta.year or meta.academic)):
        meta.reason = meta.reason or 'Check document type'
    if not meta.subject and meta.code:
        meta.subject = meta.code
    if meta.role == 'Paper':
        if not meta.subject:
            meta.reason = meta.reason or 'Subject missing'
        if not (meta.year or meta.academic):
            meta.reason = meta.reason or 'Exam year missing'
    return meta

def pair(items):
    """Match within the current run. Never pick arbitrarily between paper versions."""
    index = defaultdict(list)
    def signatures(p):
        stem = words(KEY.sub(' ',QP.sub(' ',words(re.sub(r'\s*\(\d+\)$','',p.path.stem)))))
        if len(stem)>=4 and re.search('[a-z]',stem):
            yield 'filename',stem
        if p.code:
            yield 'code',p.code
        if p.subject:
            yield 'subject',compact(p.subject)
            if p.academic and p.sem and p.branch and p.exam:
                yield 'short',short_subject(p.subject)
    for paper in items:
        if paper.role=='Paper' and not (paper.reason or paper.problem):
            for token in signatures(paper):
                index[token].append(paper)
    for answer in items:
        if answer.role!='Answer key' or answer.reason or answer.problem:
            continue
        matches = {}
        for token in signatures(answer):
            for q in index[token]:
                if any(a and b and a!=b for a,b in (
                   (answer.branch,q.branch),(answer.academic,q.academic),
                   (answer.year,q.year),(answer.sem,q.sem),(answer.session,q.session),
                   (answer.exam,q.exam),(answer.code,q.code),(answer.variant,q.variant))):
                    continue
                local = answer.path.parent == q.path.parent
                same_year = ((answer.year and answer.year == q.year) or
                             (answer.academic and answer.academic == q.academic))
                if token[0]=='short' and not (compact(answer.subject)==compact(short_subject(q.subject))
                                              or compact(q.subject)==compact(short_subject(answer.subject))):
                    continue
                if token[0]=='filename':
                    if not (local and (answer.subject or answer.code) or same_year and
                            (answer.code or answer.subject and compact(q.subject)==compact(answer.subject))):
                        continue
                    score = 6
                else:
                    if not (same_year and ((answer.session and answer.session==q.session) or
                            (answer.exam and answer.exam==q.exam) or local and answer.variant)):
                        continue
                    score = {'code':4,'subject':2,'short':1}[token[0]]
                score += int(local)*10
                identity = (q.digest or str(q.path),q.branch,q.sem,q.academic,q.exam,q.subject,q.variant)
                if identity not in matches or score>matches[identity][0]:
                    matches[identity] = (score,q)
        if not matches:
            answer.reason = 'No matching paper'
            continue
        best = max(s for s,_ in matches.values())
        choices = [q for s,q in matches.values() if s==best]
        if len(choices)!=1:
            answer.reason = 'Several possible papers'
            continue
        q = choices[0]
        answer.partner = str(q.path)
        for field in ('subject','sem','code','year','session','exam','variant','branch','academic'):
            setattr(answer,field,getattr(q,field))
