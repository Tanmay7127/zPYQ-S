"""Academic metadata used by the website export. No disk writes here."""
import calendar
import re

STUDY = ('FY', 'SY', 'TY', 'LY', 'Year 5', 'Year 6')
CYCLE = re.compile(r'(?<!\d)(?<!\d[./-])((?:19|20)?\d{2})\s*(?:[-–—/]|to)\s*((?:19|20)?\d{2})(?!\d|[./-]\d)', re.I)
BRANCHES = {
    'CSE-DS': r'cse[ -]?(?:ds|data science)|csds|computer science (?:and |& )?engineering (?:data science|ds)',
    'CSE-AIML': r'cse[ -]?(?:aiml|ai ml|ai and ml)|csaiml',
    'CSE-ICB': r'cse[ -]?icb|cse iot',
    'AI-DS': r'ai[ -]?(?:and |& )?ds|artificial intelligence (?:&|and) data science',
    'AI-ML': r'ai[ -]?(?:and |& )?ml|artificial intelligence (?:&|and) machine learning',
    'CSE': r'cse|computer science (?:& |and )?engineering',
    'COMP': r'comps?|computer eng(?:ineering|g)',
    'IT': r'it|information technology',
    'EXTC': r'extc|e[ -]?(?:&|and)?[ -]?tc|electronics (?:and|&) telecommunication(?: engineering)?',
    'ELEX': r'elex|electronics engineering',
    'MECH': r'mech(?:anical)?(?: eng(?:ineering|g))?',
    'CIVIL': r'civil(?: engineering)?',
    'CHEM': r'chem(?:ical engineering)?',
    'BIOMED': r'biomed(?:ical engineering)?',
    'PROD': r'prod(?:uction engineering)?',
    'EE': r'ee|electrical engineering',
    'Common': r'all (?:branches|programmes|programs)|common',
}
BRANCH_RE = re.compile(r'\b(?:'+'|'.join(f'(?P<b{i}>{pattern})' for i,pattern in enumerate(BRANCHES.values()))+r')\b',re.I)
YEAR_LABEL = re.compile(r'\b(?:fy|sy|ty|ly|by|btech|first year|second year|third year|final year)\b',re.I)
EXAM_RE = re.compile(r'\b(?:re[ -]*(?:ese|end[ -]*sem(?:ester)?(?: exam(?:ination)?)?)|esre|ese|end[ -]*sem(?:ester)?(?: exam(?:ination)?)?)\b',re.I)


def study_year(sem):
    return STUDY[(int(sem)-1)//2] if sem and 1 <= int(sem) <= 12 else ''


def academic_range(text):
    starts = set()
    for m in CYCLE.finditer(text):
        if re.search(r'\b(?:batch|pattern|scheme|regulation)\s*[: -]*$',text[:m.start()],re.I):
            continue
        start = int(m[1])
        if len(m[1]) == 2:
            start += 1900 if start >= 80 else 2000
        end = int(m[2])
        if (end == start+1 if len(m[2]) == 4 else end == (start+1)%100):
            starts.add(start)
    if len(starts)==1:
        start = starts.pop()
        return f'{start}-{(start+1)%100:02d}'
    return ''


def academic_year(p):
    if p.academic:
        return p.academic
    if not p.year:
        return ''
    if p.session and p.session in calendar.month_abbr:
        second = list(calendar.month_abbr).index(p.session) <= 6
    elif p.session in ('Summer','Spring','Winter','Autumn','Fall','Monsoon'):
        second = p.session in ('Summer','Spring')
    elif p.sem:
        second = int(p.sem)%2 == 0
    else:
        return ''
    start = int(p.year)-second
    return f'{start}-{(start+1)%100:02d}'


def normalize(value):
    return ' '.join(re.sub(r'[_(),.:–—-]+',' ',value).split())


def branch_from(raw, folders, lines):
    labels = [line for line in lines if re.search(
        r'\b(?:branch|dept|department|program(?:me)?|speciali[sz]ation|b\.?\s*tech|sem(?:ester)?)\b',line,re.I)]
    # Prefer explicit department names to subject abbreviations such as DS.
    exact = [line for line in lines if BRANCH_RE.fullmatch(normalize(line))]
    for value in [*labels,*exact,raw,*folders]:
        hits = {list(BRANCHES)[int(m.lastgroup[1:])] for m in BRANCH_RE.finditer(normalize(value))}
        if len(hits) == 1:
            return hits.pop()
        if hits:
            return ''
    return ''


def exam_from(values):
    result = ''
    for value in values:
        s = normalize(value).lower()
        for pattern,kind in (
            (r'mid ?(?:sem(?:ester)?|term)|mse|re ?mse','Midterm'),
            (r'internal(?: assessment)?|unit test|cia|ise|class test|in sem(?:ester)?','Internal'),
            (r're ?(?:ese|end ?sem(?:ester)?|exam(?:ination)?)|esre|supplementary|backlog|atkt|retest|repeater','RE-ESE'),
            (r'final exam(?:ination)?|end ?sem(?:ester)?|ese|regular exam(?:ination)?','ESE')):
            if re.search(r'\b(?:'+pattern+r')\b',s):
                if kind != 'ESE':
                    return kind
                result = kind
                break
    return result


def short_subject(title):
    s = normalize(title)
    if re.fullmatch(r'data ?base management systems?',s,re.I):
        return 'DBMS'
    tokens = re.findall(r'[A-Za-z0-9]+',s)
    if len(tokens)<2:
        return s.upper() if len(s)<=5 else s
    return ''.join(t.upper() if t.isdigit() or re.fullmatch(r'[IVX]+',t)
                   else t[0].upper() for t in tokens if t.lower() not in ('of','the','and','for','to','in')) or s


def defaults(options):
    branch = options.get('branch','').strip()
    sem = str(options.get('sem',''))
    exam = options.get('exam','')
    year = str(options.get('academic','')).strip()
    if sem and sem not in map(str,range(1,13)):
        raise ValueError('Choose a semester from 1 to 12.')
    if exam not in ('','ESE','RE-ESE'):
        raise ValueError('Choose ESE or RE-ESE.')
    if len(branch)>45 or (branch and not any(c.isalnum() for c in branch)):
        raise ValueError('Enter a branch name of up to 45 characters.')
    if year and not (CYCLE.fullmatch(year) and academic_range(year)):
        raise ValueError('Use consecutive academic years, for example 2021-22.')
    return dict(branch=branch,sem=sem,exam=exam,academic=academic_range(year))


def prepare(p, fallback):
    if p.role=='Other' or p.problem:
        return
    if p.exam in ('Internal','Midterm'):
        p.role = 'Other'
        p.reason = 'Outside ESE and RE-ESE'
        return
    for field in ('sem','branch','exam'):
        if not getattr(p,field):
            setattr(p,field,fallback[field])
    p.academic = academic_year(p) or (fallback['academic'] if not p.year else '')
    if p.academic and p.reason=='Exam year missing':
        p.reason = ''
    if p.role=='Paper' and not p.reason:
        missing = [label for field,label in [('academic','academic year'),('sem','semester'),
                   ('branch','branch'),('exam','exam type')] if not getattr(p,field)]
        if missing:
            p.reason = 'Missing ' + ', '.join(missing)
