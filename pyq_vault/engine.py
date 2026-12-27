"""PDF extraction, transparent classification, and question analytics."""
from __future__ import annotations
import hashlib
import os
import re
import shutil
import subprocess
import tempfile
import unicodedata
from collections import Counter, defaultdict
from pathlib import Path, PureWindowsPath
from difflib import SequenceMatcher
import fitz

UNKNOWN = "Unknown"
MAX_YEAR = 2100
FIELDS = ("institution", "program", "semester", "subject", "code", "year", "session", "exam", "pattern", "paper_set")
QUESTION_PAPER, ANSWER_KEY, OTHER = "Question paper", "Answer key", "Other"
DOCUMENT_TYPES = (QUESTION_PAPER, ANSWER_KEY, OTHER)
KEY_MARKERS = r"answer\s*keys?|model\s+(?:answers?|solutions?)|suggested\s+answers?|marking\s+schemes?|answer\s+schemes?|worked\s+solutions?|solutions?\s+manuals?|solved\s+papers?|official\s+solutions?|solution\s+keys?"
STOP = set("a an the in on of to for from with and or by as is are was were be been it its this that these those what which why how state define explain describe discuss write list short note question answer marks following any each given using show find calculate".split())

def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024*1024), b""):
            h.update(chunk)
    return h.hexdigest()

def norm(s):
    s = unicodedata.normalize("NFKC", str(s)).casefold()
    return " ".join(re.findall(r"[^\W_]+", s, flags=re.UNICODE))

def tokens(s):
    return {x for x in norm(s).split() if x not in STOP and len(x)>1}

def contains(text, phrase):
    p = norm(phrase)
    return bool(p and f" {p} " in f" {norm(text)} ")

def safe_component(value, limit=70):
    v = unicodedata.normalize("NFKC", str(value or UNKNOWN))
    v = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", v).strip(" .")
    v = re.sub(r"\s+", " ", v)[:limit].rstrip(" .") or UNKNOWN
    if re.match(r"^(CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9])(?:\.|$)", v, re.I):
        v = "_" + v
    return v

def destination(root, paper):
    """One folder layout, using only sanitized single path components."""
    get = lambda k: safe_component(paper.get(k))
    folder = Path(root) / get("institution") / get("program") / ("Semester " + get("semester")) / get("subject")
    parts = [get("code"),get("subject"),get("year"),get("session"),get("exam")]
    if paper.get("paper_set", UNKNOWN) not in ("", UNKNOWN): parts.append("Set " + get("paper_set"))
    name = safe_component(" - ".join(parts), 150)
    suffix = {QUESTION_PAPER:" - Question Paper",ANSWER_KEY:" - Answer Key"}.get(paper.get("document_type"),"")
    return folder / (name + suffix + ".pdf")

def answer_destination(paper_path):
    """Preserve the actual question-paper stem, including any collision suffix."""
    p = Path(paper_path)
    stem = re.sub(r" - Question Paper$", "", p.stem, flags=re.I)
    return p.with_name(stem + " - Answer Key.pdf")

def lexical_path(path):
    """Inspect both Windows and POSIX catalog paths on any host."""
    return PureWindowsPath(path) if "\\" in str(path) else Path(path)

def filename_role(path):
    filename = norm(lexical_path(path).stem)
    if re.search(r"\b(?:ans|ak|" + KEY_MARKERS + r")\b|\b(?:solutions?|answers)$", filename):
        return ANSWER_KEY
    if re.search(r"\b(?:qp|pyq|question papers?)\b", filename):
        return QUESTION_PAPER
    return None

def document_kind(text, path, looks_paper=False):
    """Use explicit headings or filename labels, not mentions in question instructions."""
    filename = norm(lexical_path(path).stem)
    header = [norm(l) for l in text.splitlines() if l.strip()][:30]
    marker = r"(?:" + KEY_MARKERS + r"|solutions|answers)"
    if filename_role(path)==ANSWER_KEY:
        return ANSWER_KEY
    if any(re.match(r"^(?:(?:official|provisional|final|revised|exam|examination|question paper)\s+)*" + marker + r"\b", line)
           and not re.match(r"^(?:answers?|solutions?)\s+(?:any|all|the following|to be|must|should|are)\b",line)
           for line in header):
        return ANSWER_KEY
    if any(len(line.split())<=14 and re.search(r"\b(?:" + KEY_MARKERS + r")$",line)
           and not re.match(r"^(?:do not|refer|see|check|use|write|attach|submit|compare|explain)\b",line)
           for line in header[:15]):
        return ANSWER_KEY
    if known_nonpaper(text,path):
        return OTHER
    return QUESTION_PAPER if looks_paper or filename_role(path)==QUESTION_PAPER else OTHER

def known_nonpaper(text,path):
    """Only clear document labels are excluded from the question-paper review queue."""
    marker=r"(?:syllabus|course outline|lecture notes|time\s*table|academic calendar|assignment|laboratory manual|lab manual|textbook)"
    lines=[norm(l) for l in text.splitlines() if l.strip()][:15]
    filename=norm(Path(path).stem)
    return (any(re.match(r"^"+marker+r"\b",line) for line in lines)
            or bool(re.search(r"(?:^|\b)"+marker+r"(?:\b|$)",filename)
                        and not re.search(r"\b(?:question paper|exam paper|pyq|qp)\b",filename)))

def detect_paper_set(header, filename):
    sources=[line for line in header.splitlines()[:20] if
             re.match(r"\s*(?:set|paper\s+set|booklet)\b",line,re.I) or
             re.search(r"\b(?:examination|exam|question paper|answer key)\b",line,re.I)]
    sources.append(filename.replace("_"," ").replace("-"," "))
    for source in sources:
        m = re.search(r"\b(?:(?:paper|question paper|booklet)\s+)?set\s*[:=\- ]+([A-Z]|\d{1,3})\b", source, re.I)
        if m: return m.group(1).upper()
        m = re.search(r"\b(?:booklet|paper)\s+(?:series|set)\s*[:=\- ]*([A-Z]|\d{1,3})\b",source,re.I)
        if m: return m.group(1).upper()
    return UNKNOWN

def normalized_pair_stem(path):
    stem = norm(lexical_path(path).stem)
    stem = re.sub(r"\b(?:" + KEY_MARKERS + r"|question\s+papers?|solutions?|answers|pyqs?|qp|ak|ans)\b"," ",stem)
    return " ".join(stem.split())

PAIR_GENERIC={"exam","examination","paper","test","semester","sem","end","mid","final","internal",
              "winter","summer","spring","autumn","fall","monsoon","set","booklet","scan","file","unnamed",
              "document","copy","pdf","january","february","march","april","may","june","july","august",
              "september","october","november","december"}

def prepare_pair(row):
    def value(k):
        v=row.get(k,UNKNOWN)
        if not v or v==UNKNOWN: return ""
        if k=="subject" and "Verify subject:" in row.get("notes","") and not row.get("confirmed"): return ""
        return re.sub(r"\W","",norm(v)) if k=="code" else norm(v)
    path=lexical_path(row.get("original_path") or row["path"])
    stem=normalized_pair_stem(path)
    meaningful=any(any(c.isalpha() for c in t) and t not in PAIR_GENERIC and
                   not re.fullmatch(r"(?:scan|file|doc|paper|exam|sem|test|set)\d+",t) for t in stem.split())
    return {k:value(k) for k in FIELDS},path.parent,stem,meaningful,archive_filename(path)[0]

def pair_evidence(answer, paper, prepared_answer=None, prepared_paper=None, question_cache=None):
    """Return (strong, score, reason); genuine exam conflicts block automatic links."""
    av,ap,a_stem,meaningful,a_title=prepared_answer or prepare_pair(answer)
    pv,bp,b_stem,_,b_title=prepared_paper or prepare_pair(paper)
    same_folder=ap==bp
    specific_stem=(a_stem==b_stem and len(a_stem)>=6 and len(a_stem.split())>=2
                   and meaningful and (same_folder or (av["year"] and av["year"]==pv["year"])))
    strict_local=(same_folder and specific_stem and a_title and subject_agrees(a_title,b_title)
                  and not answer.get("confirmed") and not paper.get("confirmed"))
    same=set()
    for k in FIELDS:
        a,b=av[k],pv[k]
        if a and b:
            if a!=b:
                # Shared papers frequently have a generic/different degree on one OCR header.
                # Identical explicitly named local files establish the subject and branch context;
                # do not relax contradictions in date, code, semester, set or exam type.
                if strict_local and k in ("program","institution"): continue
                return None
            same.add(k)
    identity=bool({"subject","code"} & same)
    year="year" in same
    # Question wording is useful for worked solutions that repeat question text.
    # Require two substantial matching questions, not shared headers or answer letters.
    overlap = 0
    if (identity or year) and not specific_stem:
        def question_tokens(row):
            cache_key=row.get("id",row.get("path"))
            if question_cache is not None and cache_key in question_cache:
                return question_cache[cache_key]
            words=[tokens(q["text"]) for q in extract_questions(row.get("text",""))]
            result=tuple({frozenset(q) for q in words if len(q)>=4})
            if question_cache is not None: question_cache[cache_key]=result
            return result
        aqs=list(question_tokens(answer)); pqs=question_tokens(paper)
        for p in pqs:
            if not aqs: break
            best=max(range(len(aqs)),key=lambda i:jaccard(aqs[i],p))
            if jaccard(aqs[best],p)>=.75:
                overlap+=1; aqs.pop(best)
    strong_text = overlap>=2 and (identity or year)
    if not ((identity and (year or bool({"session","exam"} & same))) or specific_stem or strong_text): return None
    full_exam = identity and year and {"session","exam"} <= same
    reasons = []
    if full_exam: reasons.append("subject/code, year, session and exam match")
    if specific_stem: reasons.append("matching filename")
    if strong_text: reasons.append(f"{overlap} matching question texts")
    if "paper_set" in same: reasons.append("same paper set")
    score = len(same)*3 + (35 if specific_stem else 0) + (30 if specific_stem and same_folder else 0) + (35 if strong_text else 0)
    return bool(full_exam or specific_stem or strong_text),score,", ".join(reasons) or "partial exam metadata"

def tesseract_path():
    found = shutil.which("tesseract")
    if found:
        return found
    for env in ("ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA"):
        base = os.environ.get(env)
        if base:
            p = Path(base) / "Tesseract-OCR" / "tesseract.exe"
            if p.is_file(): return str(p)
    return ""

def extract_pdf(path, ocr=False, language="eng", tesseract=None, cancelled=None, page_progress=None):
    """Returns (text, page count, used OCR, warnings); never writes the PDF."""
    chunks, warnings, used = [], [], False
    exe = tesseract or tesseract_path() if ocr else ""
    if ocr and not exe:
        warnings.append("OCR unavailable (install Tesseract).")
    with fitz.open(str(path)) as doc:
        if doc.needs_pass:
            raise ValueError("Password-protected PDF: unlock a copy before scanning.")
        count = len(doc)
        with tempfile.TemporaryDirectory(prefix="pyq_ocr_") as tmp:
            for i, p in enumerate(doc):
                if cancelled and cancelled(): raise InterruptedError("Scan cancelled")
                if page_progress: page_progress(i+1,count,"Reading page")
                t = p.get_text("text", sort=True)
                if len(norm(t)) < 80:
                    if ocr and exe:
                        try:
                            if page_progress: page_progress(i+1,count,"OCR page")
                            img = Path(tmp) / "page.png"
                            scale = min(2.5, 2800 / max(p.rect.width, p.rect.height, 1))
                            p.get_pixmap(matrix=fitz.Matrix(scale, scale), alpha=False).save(str(img))
                            result = subprocess.run([exe, str(img), "stdout", "-l", language, "--psm", "3"],
                                capture_output=True, timeout=90, check=True, encoding="utf-8", errors="replace",
                                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
                            if len(norm(result.stdout)) > len(norm(t)):
                                t, used = result.stdout, True
                        except (OSError, subprocess.SubprocessError, ValueError) as e:
                            warnings.append(f"Page {i+1}: OCR failed ({type(e).__name__})")
                    if len(norm(t)) < 30:
                        warnings.append(f"Page {i+1}: little or no readable text")
                chunks.append(t)
        return "\n\f\n".join(chunks), count, used, warnings

def label(lines, pattern):
    for line in lines:
        match = re.match(r"\s*(?:" + pattern + r")\s*[:=–—-]\s*(.{2,100})$", line, re.I)
        if match:
            return match.group(1).strip()
    return UNKNOWN

def semester_value(s):
    m = re.search(r"\b(?:semester|sem)\s*[-.: ]*\s*(1[0-2]|[1-9]|XII|XI|VIII|VII|VI|IV|IX|III|II|V|X|I)\b", s, re.I)
    if not m: return UNKNOWN
    # "Sem-I-III-V-VII" describes an archive, not an individual semester.
    if re.match(r"\s*[-_/, &]+\s*(?:1[0-2]|[1-9]|XII|XI|VIII|VII|VI|IV|IX|III|II|V|X|I)\b",s[m.end():],re.I):
        return UNKNOWN
    a = m.group(1).upper()
    romans = {"I":1,"II":2,"III":3,"IV":4,"V":5,"VI":6,"VII":7,"VIII":8,"IX":9,"X":10,"XI":11,"XII":12}
    return str(romans.get(a, a))

SUBJECT_EXCLUDES=re.compile(r"\b(?:university|institute|college|board|exam(?:ination)?|paper|syllabus|course outline|lecture notes|"+KEY_MARKERS+r"|solutions?|answers?|questions?|unit|module|course code|subject code|semester|programme?|degree|branch|department|class|max(?:imum)? marks|total marks|marks?|duration|time allowed|instructions?|date|winter|summer|spring|autumn|fall|pattern|regulation|b\.?tech|m\.?tech|b\.?e\.?|m\.?e\.?|section|compulsory|attempt|seat|roll|hours?|minutes?|page|academic|scheme|test|assessment|downloads?|documents?|archive|old|new|misc|folder|study material)\b",re.I)
MONTHS = r"jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|jul(?:y)?|aug(?:ust)?|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?"
YEAR_PATTERN=r"(?<!\d)(19[8-9]\d|20\d{2}|2100)(?!\d)"

SESSION_PATTERN=r"(?:"+MONTHS+r"|summer|winter|spring|autumn|fall|monsoon)"
MONTH_NAMES=dict(zip(("jan","feb","mar","apr","may","jun","jul","aug","sep","oct","nov","dec"),
                     ("January","February","March","April","May","June","July","August","September","October","November","December")))
# Only a true period such as Dec 2024 / 2024-Dec counts as a dated sitting.
COHORT_RANGE=re.compile(r"(?<!\d)(?:19[89]\d|20\d{2})\s*[-–—/]\s*(?:19[89]\d|20\d{2}|\d{2})(?!\d)")
def session_name(value):
    return MONTH_NAMES.get(value.lower()[:3],value.title())

def dated_periods(value):
    value=COHORT_RANGE.sub(" ",value).replace("_"," ").replace("-"," ")
    periods=set()
    for m in re.finditer(r"(?<!\w)("+SESSION_PATTERN+r")\s*[,./ ]+("+YEAR_PATTERN+r")\b|(?<!\w)("+YEAR_PATTERN+r")\s*[,./ ]+("+SESSION_PATTERN+r")\b",value,re.I):
        # YEAR_PATTERN contains a capturing group itself; use a simpler parse of the match.
        year=re.search(YEAR_PATTERN,m.group(0)).group(0)
        session=re.search(r"\b"+SESSION_PATTERN+r"\b",m.group(0),re.I).group(0)
        periods.add((year,session_name(session)))
    # "Aug Sept" or "Jun Jul" isn't a unique sitting even with a single year.
    if len(periods)==1:
        period=next(iter(periods))
        sessions={session_name(m.group(0)) for m in re.finditer(r"\b"+SESSION_PATTERN+r"\b",value,re.I)}
        if len(sessions)>1:
            periods.update((period[0],session) for session in sessions)
    return periods

def archive_period(path):
    p=lexical_path(path)
    # The closest explicitly dated folder is more specific than a multi-sitting parent.
    for parent in p.parents:
        periods=dated_periods(parent.name)
        if periods: return periods
    return set()

def exam_date(lines,path):
    p=lexical_path(path)
    folder=archive_period(p)
    filename=dated_periods(p.stem)
    header=set()
    bare=set()
    explicit_year=set()
    for line in lines:
        if re.search(r"\b(?:academic\s*year|batch|cohort|admission|regulation|curriculum|pattern)\b|\bA[.]?Y[.]?\s*[:.-]",line,re.I):
            if not re.search(r"\b(?:exam(?:ination)?|date|session)\b",line,re.I):
                continue
            line=COHORT_RANGE.sub(" ",line)
            line=re.sub(r"\b(?:academic\s*year|batch|cohort|admission|regulation|curriculum|pattern)\s*[:=-]?\s*"+YEAR_PATTERN,line,flags=re.I)
            line=re.sub(YEAR_PATTERN+r"\s+(?:pattern|regulation)\b"," ",line,flags=re.I)
        # Exclude exam questions and bare year ranges; accept explicit exam/date labels.
        if re.search(r"\b(?:exam(?:ination)?|date|session|year|"+SESSION_PATTERN+r")\b",line,re.I):
            header.update(dated_periods(line))
        if re.search(r"\bdate\s*[:=-]?",line,re.I):
            match=re.search(r"(?<!\d)([0-3]?\d)[/.-]([01]?\d)[/.-]("+YEAR_PATTERN+r")\b",line)
            if match and 1<=int(match[2])<=12 and 1<=int(match[1])<=31:
                header.add((match[3],list(MONTH_NAMES.values())[int(match[2])-1]))
        if re.search(r"\b(?:exam(?:ination)?|year|date|session)\b",line,re.I):
            bare.update(re.findall(YEAR_PATTERN,COHORT_RANGE.sub(" ",line)))
        m=re.search(r"\bexam(?:ination)?\s+year\s*[:=-]?\s*"+YEAR_PATTERN,COHORT_RANGE.sub(" ",line),re.I)
        if m: explicit_year.add(m[1])
    sources=[header,filename,folder]
    specific=[next(iter(x)) for x in sources if len(x)==1]
    notes=[]
    if specific:
        years={y for y,_ in specific}|explicit_year
        months={s for _,s in specific if s in MONTH_NAMES.values()}
        seasons={s for _,s in specific if s not in MONTH_NAMES.values()}
        if len(years)>1 or len(months)>1 or (not months and len(seasons)>1):
            return UNKNOWN,UNKNOWN,["Multiple possible years or exam sessions; explicit dates disagree."]
        # An ambiguous header/folder must include a compatible interpretation.
        for source in sources:
            if len(source)>1 and not any(y in years and (s in months or s in seasons or not months or s not in MONTH_NAMES.values()) for y,s in source):
                return UNKNOWN,UNKNOWN,["Multiple possible years or exam sessions; explicit dates disagree."]
        year=next(iter(years)); session=next(iter(months or seasons))
        if len(folder)==1:
            notes.append("Exam sitting from dated archive folder.")
        return year,session,notes
    all_periods=header|filename|folder
    if all_periods:
        ys={y for y,_ in all_periods}
        if len(ys)==1:
            return next(iter(ys)),UNKNOWN,["Multiple possible years or exam sessions; verify."]
        return UNKNOWN,UNKNOWN,["Multiple possible years or exam sessions; verify."]
    # Last resort: explicitly labeled exam year, then a standalone filename year.
    name_years=set(re.findall(YEAR_PATTERN,COHORT_RANGE.sub(" ",p.stem)))
    if bare and name_years and bare!=name_years:
        return UNKNOWN,UNKNOWN,["Multiple possible years; filename and header disagree."]
    years=bare or name_years
    if len(years)==1:
        return next(iter(years)),UNKNOWN,notes
    if len(years)>1: notes.append("Multiple possible years; verify.")
    return UNKNOWN,UNKNOWN,notes

def subject_title(value,short=False):
    v=re.sub(r"[_-]+"," ",str(value)).strip(" .")
    v=re.sub(r"\s+"," ",v)
    if not (3<=len(v)<=85 and sum(c.isalpha() for c in v)>=3): return ""
    if SUBJECT_EXCLUDES.search(v) or re.search(r"[:?=]|\d{4}|\b(?:sem|"+MONTHS+r")\b",v,re.I): return ""
    if re.match(r"^(?:Q\d+|\d+|(?:define|explain|describe|discuss|answer|attempt|solve|state|write|note|choose|all)\b)",v,re.I): return ""
    if v.casefold() in {"general","unknown","untitled","miscellaneous","pdfs","notes","scan","scans","files","sample","samples","djsce","pyqs","pyq","qp","qp papers"}: return ""
    if not short and (len(v.split())<2 or len(v.split())>9): return ""
    if not short and re.fullmatch(r"[A-Za-z]{1,8}[- ]?\d{1,8}",v): return ""
    return v

def subject_acronym(value):
    words=[w for w in norm(value).split() if w not in {"and","of","for","the","in","to","a","&"}]
    return "".join(w[0] for w in words) if len(words)>1 else ""

def subject_agrees(a,b):
    if not a or not b: return False
    na,nb=norm(a),norm(b)
    return na==nb or (len(na)>=3 and na==subject_acronym(b)) or (len(nb)>=3 and nb==subject_acronym(a))

def filename_subject(path):
    name=lexical_path(path).stem.replace("_"," ").replace("-"," ")
    name=re.sub(r"\b(?:19[89]\d|20\d{2}|2100|(?:semester|sem)\s*[IVX\d]+|mid\s*sem(?:ester)?|end\s*sem(?:ester)?|in\s*sem(?:ester)?|question\s*papers?|exam(?:ination)?|paper|pyqs?|qp|ak|ans|winter|summer|spring|autumn|fall|monsoon|"+MONTHS+r"|pdf|set\s*[A-Z0-9]+|"+KEY_MARKERS+r"|solutions?|answers)\b"," ",name,flags=re.I)
    return subject_title(name,short=True)

ARCHIVE_CODE=r"[A-Z]{2,6}\d{2}[A-Z]{1,12}\d[A-Z0-9]{1,7}"
def archive_filename(path):
    """Extract explicit title/code from named QP/ANS archive templates."""
    stem=lexical_path(path).stem
    # e.g. QP_Final-Exam_<title>(<code>)_Semester III_2024-2025
    m=re.match(r"^(?:QP|ANS|AK)[ _-]+(?:Final[ _-]+Exam|Re[ _-]*Exam|Regular[ _-]+Exam)[ _-]+(.+?)\s*\(("+ARCHIVE_CODE+r")\)[ _-]+(?:Semester|Sem)\b",stem,re.I)
    if m:
        title=subject_title(m[1],short=True)
        if title: return title,m[2].upper()
    # Leading role + semester + known branch labels + subject.
    m=re.match(r"^(?:QP|ANS|AK)[ _-]+Sem(?:ester)?[ _-]+(?:XII|XI|VIII|VII|VI|IV|IX|III|II|V|X|I|1[0-2]|[1-9])[ _-]+(.+)$",stem,re.I)
    if m:
        name=m[1]
        branch=r"(?:All[ _-]+Branches|AIDS|AIML|CSEDS|CSEICB|COMPS?|EXTC|MECH|CHEM|IT|OE|PE|Final)"
        name=re.sub(r"^(?:"+branch+r"[ _-]+)+","",name,flags=re.I)
        # Only accept an explicit delimited multi-word title after recognized prefix.
        if name!=m[1]:
            title=subject_title(re.sub(r"\s*\(\d+\)$","",name),short=True)
            if title: return title,UNKNOWN
    # Subject first, then a distinct QP/ANS/AK marker and optional branch/semester.
    m=re.match(r"^(.+?)[ _-]+(?:QP|ANS|AK)(?:[ _-]+.*)?$",stem,re.I)
    if m:
        title=subject_title(m[1],short=True)
        if title and (len(title.split())>=2 or (len(title)>=5 and len(archive_period(path))==1)):
            return title,UNKNOWN
    return "",UNKNOWN

def infer_subject(lines,path,out,header):
    """Choose a credible header title, or corroborate a folder/filename title."""
    name=filename_subject(path)
    folders=[subject_title(p.name,short=True) for p in list(lexical_path(path).parents)[:3]]
    folders=[x for x in folders if x]
    titles=list(dict.fromkeys(subject_title(l,short=True) for l in lines[:18]))
    titles=[x for x in titles if x and not re.fullmatch(r"[A-Z\d]{2,10}",x)]
    corroborated=[t for t in titles if any(subject_agrees(t,h) for h in [name,*folders])]
    if len(corroborated)==1:
        return corroborated[0],"Inferred subject: header and filename/folder agree."
    if len(corroborated)>1:
        return corroborated[0],"Verify subject: multiple plausible header titles."
    # A unique title in a structured examination header is stronger than a casual filename.
    structured=sum(out[k]!=UNKNOWN for k in ("institution","program","semester","code"))
    exam=bool(re.search(r"\b(?:question paper|examination|exam|maximum marks|total marks|time allowed)\b",header,re.I))
    if len(titles)==1 and structured>=2 and exam and out["code"]!=UNKNOWN and subject_title(titles[0]):
        return titles[0],"Inferred subject: unique title in a structured examination header."
    folder_match=[f for f in folders if subject_agrees(f,name) or contains(header,f)]
    if len(set(folder_match))==1:
        return folder_match[0],"Inferred subject: folder agrees with filename or document header."
    if titles:
        return titles[0],"Verify subject: inferred from an unlabeled header." if len(titles)==1 else "Verify subject: multiple plausible header titles."
    if name and not re.fullmatch(r"(?:unknown|scan|file|document|untitled|img|image) *[0-9]*",name,re.I):
        return name,"Verify subject: inferred from filename."
    return UNKNOWN,""

def classify(text, path, profiles=()):
    # Prefer document headers; use filename and directory hints only as fallback.
    lines = [l.strip() for l in text.splitlines() if l.strip()][:45]
    # Metadata normally precedes Q1. Avoid interpreting dates and topic phrases
    # in the examination questions as the paper's academic identity.
    for i,l in enumerate(lines):
        if i>0 and re.match(r"^(?:Q(?:uestion)?\.?\s*\d+\b|\d+[.)]\s+\S+)",l,re.I):
            lines=lines[:i]; break
    header = "\n".join(lines)
    p = lexical_path(path)
    hints = " ".join([p.stem] + [x.name for x in list(p.parents)[:3]]).replace("_"," ")
    search = header + "\n" + hints
    out = dict.fromkeys(FIELDS, UNKNOWN)
    out["subject"] = label(lines, r"(?:subject|sub\.?)\s*(?:name|title)?|course(?: name| title)?|paper(?: title| name)?|module(?: title| name)?")
    # Remove trailing inline metadata in common formats.
    if out["subject"] != UNKNOWN:
        out["subject"] = re.split(r"\s+(?:code|semester|sem|date|time|max(?:imum)? marks)\s*[:=-]", out["subject"], 1, flags=re.I)[0].strip()
        if re.fullmatch(r"[A-Z]{1,6}[- ]?\d{2,6}", out["subject"], re.I):
            out["code"], out["subject"] = out["subject"], UNKNOWN
    out["institution"] = label(lines, r"university|institution|college|institute|school|board")
    if out["institution"] == UNKNOWN:
        out["institution"] = next((l for l in lines[:12] if re.search(r"\b(?:university|college|institute|polytechnic|examination board)\b", l,re.I) and 5 < len(l)<90 and not re.search(r"^subject|^course|^program",l,re.I)),UNKNOWN)
    if any(parent.name.casefold()=="djsce" for parent in p.parents):
        if out["institution"]==UNKNOWN or re.search(r"\bsanghvi\b",out["institution"],re.I):
            out["institution"]="D. J. Sanghvi College of Engineering"
    out["program"] = label(lines, r"program(?:me)?|degree|branch|department|class")
    if out["program"] == UNKNOWN:
        m = re.search(r"\b(?:B\.?\s*Tech|M\.?\s*Tech|B\.?\s*E\.?|M\.?\s*E\.?|B\.?\s*Sc\.?|M\.?\s*Sc\.?|BCA|MCA|BBA|MBA|B\.?\s*Com|M\.?\s*Com|Diploma)(?=\s|[,(/-]|$)", header, re.I)
        if m: out["program"] = m.group(0).strip()
    out["semester"] = semester_value(header)
    if out["semester"] == UNKNOWN:
        out["semester"] = next((v for v in (semester_value(n.replace("_"," ")) for n in [p.stem,*[x.name for x in p.parents]]) if v!=UNKNOWN),UNKNOWN)
    code = label(lines, r"(?:subject|sub\.?|paper|course|module)\s*(?:code|id|no\.?|number)")
    if code != UNKNOWN:
        m = re.match(r"[A-Za-z0-9]+(?:[- /][A-Za-z0-9]+){0,2}", code)
        out["code"] = m.group(0) if m else code
    if out["code"] == UNKNOWN:
        m = re.search(r"\b(?:subject|paper|course)\s*code\s*[:=-]?\s*([A-Z]{1,8}\s*-?\s*\d{2,8}|\d{4,8})\b", header, re.I)
        if m: out["code"] = m.group(1).strip()
    # A code and title on the same header line provide independent evidence.
    if out["subject"]==UNKNOWN:
        pairs=[]
        for line in lines[:16]:
            m=re.fullmatch(r"(?:subject|course|paper)?\s*(?:code)?\s*[:\-]?\s*([A-Z]{2,9}\d{3,6}[A-Z]?)\s*[-:–—/]\s*(.{4,80})",line)
            if m and subject_title(m[2]) and m[1][:3] not in ("SEM","DEC","NOV","MAY","JAN"):
                pairs.append((m[1],m[2]))
        if len(pairs)==1 and out["code"] in (UNKNOWN,pairs[0][0]):
            out["code"],out["subject"]=pairs[0]
    archive_title,archive_code=archive_filename(p)
    notes=[]
    if archive_code!=UNKNOWN:
        if out["code"]==UNKNOWN:
            out["code"]=archive_code
        elif norm(out["code"])!=norm(archive_code):
            notes.append("Verify course code: header and archive filename disagree.")
    if archive_title and out["subject"]==UNKNOWN:
        out["subject"]=archive_title
        notes.append("Inferred subject: explicit archive filename.")
    elif archive_title:
        if subject_agrees(out["subject"],archive_title) or norm(out["subject"]).startswith(norm(archive_title)+" "):
            out["subject"]=archive_title
        elif not subject_title(out["subject"],short=True):
            out["subject"]=archive_title
            notes.append("Inferred subject: explicit archive filename (header title unreadable).")
        elif SequenceMatcher(None,norm(out["subject"]),norm(archive_title)).ratio()>=.85:
            out["subject"]=archive_title
        else:
            notes.append("Verify subject: header and explicit archive filename disagree.")
    # Match user-maintained subject profiles by alias and subject code.
    scored = []
    for prof in profiles:
        aliases = [prof["subject"], *prof.get("aliases", [])]
        points = 0
        if out["subject"] != UNKNOWN and any(norm(out["subject"]) == norm(a) for a in aliases): points += 100
        if prof.get("code") and (norm(out["code"]) == norm(prof["code"]) or contains(header, prof["code"])): points += 80
        if any(contains(header, a) for a in aliases if len(norm(a))>=3): points += 30
        if any(contains(hints, a) for a in aliases if len(norm(a))>=3): points += 15
        if points:
            if prof.get("institution") and norm(out["institution"]) == norm(prof["institution"]): points += 10
            if prof.get("semester") and out["semester"] == str(prof["semester"]): points += 8
            scored.append((points, prof))
    scored.sort(key=lambda s:s[0], reverse=True)
    if scored and (len(scored)==1 or scored[0][0] > scored[1][0]):
        pr = scored[0][1]
        if out["subject"] == UNKNOWN or any(norm(out["subject"]) == norm(a) for a in [pr["subject"],*pr.get("aliases",[])]):
            out["subject"] = pr["subject"]
        if norm(out["subject"]) == norm(pr["subject"]):
            for field in ("institution","program","semester","code"):
                if out[field] == UNKNOWN and pr.get(field):
                    out[field] = str(pr[field])
    elif scored: notes.append("Multiple equally plausible subject profiles.")
    # Corroborate title hints before trusting them. Uncertain filename-only drafts
    # remain in the review queue.
    if out["subject"] == UNKNOWN:
        out["subject"],note=infer_subject(lines,p,out,header)
        if note: notes.append(note)
    # Exam pattern/regulation is optional metadata, not inferred from exam year.
    out["pattern"]=label(lines,r"(?:exam(?:ination)?\s*)?pattern|regulation|scheme|curriculum")
    if out["pattern"] == UNKNOWN:
        match=re.search(r"\b(?:20\d{2}\s+pattern|pattern\s+(?:20\d{2}|CBCS|NEP)|(?:CBCS|NEP)(?:\s+20\d{2})?)\b",header,re.I)
        if match: out["pattern"]=match.group(0)
    # Dates: use exam sittings, not curriculum/cohort years.
    out["year"],out["session"],date_notes=exam_date(lines,p)
    notes.extend(date_notes)
    for pattern, name in [
        (r"\b(?:supplementary|backlog|reappear|arrear|re[- ]?exam(?:ination)?|atkt)\b", "Supplementary"),
        (r"\b(?:end[- ]?sem(?:ester)?|end[- ]?term|final[- ]exam|regular[- ]exam|semester examination|ese|annual exam)\b", "End Sem"),
        (r"\b(?:mid[- ]?sem(?:ester)?|in[- ]?sem(?:ester)?|mid[- ]?term|midterm|mse)\b", "Mid Sem"),
        (r"\b(?:internal assessment|unit test|class test|internal test|cia|sessional)\b","Internal"),
        (r"\b(?:entrance exam|competitive exam|mock test|practice test)\b","Entrance / Practice"),
    ]:
        if re.search(pattern,search,re.I): out["exam"]=name; break
    q_count = len(re.findall(r"(?im)^\s*(?:Q(?:uestion)?\.?\s*\d+\b|\d+[.)]\s+)", text))
    signals = bool(re.search(r"\b(question paper|answer any|attempt any|maximum marks|total marks|time allowed|examination|exam duration)\b",header,re.I))
    looks_paper = signals or q_count>=3
    out["paper_set"]=detect_paper_set(header,p.stem)
    kind = document_kind(text,p,looks_paper)
    looks_paper = kind == QUESTION_PAPER
    if kind==ANSWER_KEY: notes.append("Detected answer key or solutions document.")
    elif kind==OTHER:
        notes.append("Non-PYQ document: recognized syllabus, notes or other labeled material." if known_nonpaper(text,p) else "Not clearly a question paper.")
    # A completeness signal, not a calibrated probability.
    core_fields=FIELDS[:-1]  # A paper set is optional and does not reduce completeness.
    points = sum(out[k] != UNKNOWN for k in core_fields)
    score = min(100, round(100*(points/len(core_fields))*.75 + (25 if looks_paper else 0)))
    if kind==QUESTION_PAPER and out["subject"]!=UNKNOWN and not any("Verify subject:" in n for n in notes):
        supported=any(re.match(r"^(?:subject|sub\.?|course|paper|module)\s*(?:name|title)?\s*[:=–—-]",l,re.I) for l in lines)
        if supported: notes.append("Subject from labeled field.")
        elif any(out["code"] in line and out["subject"] in line for line in lines) and out["code"]!=UNKNOWN: notes.append("Subject from labeled field.")
        elif scored and scored[0][0]>=80: notes.append("Subject from matching profile.")
    if out["subject"] == UNKNOWN: notes.append("Subject needs manual identification.")
    if out["year"] == UNKNOWN: notes.append("Exam year unknown.")
    if not text.strip(): notes.append("No text extracted.")
    return out | {"confidence":score, "paper_like":int(looks_paper), "document_type":kind, "notes":" ".join(notes)}

def shingles(txt):
    # Order-sensitive 3-word phrases, excluding tiny or empty documents.
    words = norm(txt).split()
    return set(zip(words, words[1:], words[2:])) if len(words)>=35 else set()

def jaccard(a,b):
    return len(a & b) / len(a | b) if a and b else 0.0

def parse_syllabus(text):
    """Draft unit topics from explicit Unit/Module headings; user must verify."""
    chunks = re.split(r"(?im)^\s*(?:unit|module)\s*[-:. ]*\s*(\d+|[ivx]+)\b\s*[:.\-–—]?\s*",text)
    units = {}
    for i in range(1,len(chunks)-1,2):
        label = "Unit " + chunks[i].upper()
        content = chunks[i+1].replace("\f"," ")
        pieces = re.split(r"[,;\n]+", content)
        items = [re.sub(r"\s+"," ",p).strip(" .:-") for p in pieces]
        units[label] = list(dict.fromkeys(x.lower() for x in items if 3<=len(x)<=120))[:50]
    return units

QUESTION_START = re.compile(r"^\s*(?:(?:Q(?:uestion)?\.?\s*)?(\d{1,2})(?:\s*[.):-]|\s+(?=[A-Za-z(]))|\(([a-z])\)|([a-z])[.)])\s*(.*)$",re.I)
MARKS = re.compile(r"\s*(?:\[\s*(\d+(?:\.\d+)?)\s*(?:marks?|m)?\s*\]|\(\s*(\d+(?:\.\d+)?)\s*(?:marks?|m)\s*\)|\b(\d+(?:\.\d+)?)\s*marks?\s*\)?|\(\s*(\d+(?:\.\d+)?)\s*\))\s*$",re.I)
def extract_questions(text):
    """Heuristic numbered questions and subparts, preserving page and explicit marks."""
    results=[]
    current=None
    main=None
    def finish():
        nonlocal current
        if current:
            content=" ".join(current.pop("lines")).strip()
            match=MARKS.search(content)
            current["marks"]=float(next(x for x in match.groups() if x)) if match else None
            current["text"]=content[:match.start()].strip() if match else content
            if len(norm(current["text"]))>=12 and len(norm(current["text"]).split())>=3:
                results.append(current)
        current=None
    for page, block in enumerate(text.split("\f"),1):
        for raw in block.splitlines():
            line=raw.strip()
            if not line: continue
            if re.match(r"^(?:page\s+\d+|turn over|p\.t\.o\.?|end of (?:paper|question paper)|section\s+[A-Z]\b|or\s*$|total marks|instructions?\s*:)",line,re.I):
                finish(); continue
            m=QUESTION_START.match(line)
            if m:
                number, letter1, letter2, body=m.groups()
                # Plain numbered lines before actual questions may be instructions.
                if re.match(r"^(?:all questions|figures to the right|attempt|assume suitable|use of|draw neat|answer any)\b",body,re.I) and not body.endswith("?"):
                    finish(); continue
                finish()
                if number: main=number
                letter=letter1 or letter2
                number=(main or "?") + (letter.lower() if letter else "")
                current={"number":number,"page":page,"lines":[body]}
            elif current:
                current["lines"].append(line)
    finish()
    return results

def get_units(profiles, paper):
    matches = []
    for p in profiles:
        if norm(p["subject"]) != norm(paper.get("subject")): continue
        checks=[k for k in ("institution","program","semester","code") if p.get(k)]
        if any(paper.get(k) not in ("",UNKNOWN,None) and norm(paper[k])!=norm(p[k]) for k in checks): continue
        score=sum(norm(paper.get(k))==norm(p[k]) for k in checks)
        matches.append((score,p))
    matches.sort(key=lambda x:x[0], reverse=True)
    if not matches or (len(matches)>1 and matches[0][0]==matches[1][0]): return {}
    return matches[0][1].get("units",{})

def match_unit(question, units):
    scores=[]
    qt=tokens(question)
    for unit, phrases in units.items():
        score = 0
        for phrase in phrases:
            pt=tokens(phrase)
            if not pt: continue
            if contains(question,phrase): score+= min(3,len(pt))
            elif len(pt)>=2 and pt <= qt: score+=1.5
        if score: scores.append((score,unit))
    scores.sort(reverse=True)
    if not scores or (len(scores)>1 and scores[0][0]==scores[1][0]): return "Unmapped"
    return scores[0][1]

def build_analysis(papers, profiles=(), threshold=.72):
    """Lexical repeated-question clustering within subject/institution/program/code/semester.
    Counts distinct papers and preserves source references; no semantic model required.
    """
    questions=[]; clusters=[]; groups=defaultdict(list); totals=defaultdict(lambda:[0,0,0.0])
    unknown_marks=0
    seen=set()
    for p in papers:
        if p.get("document_type",QUESTION_PAPER)!=QUESTION_PAPER or not p.get("text") or not p.get("hash") or p["hash"] in seen: continue
        seen.add(p["hash"])
        key=tuple(norm(p.get(k,UNKNOWN)) for k in ("institution","program","semester","subject","code"))
        if p.get("subject",UNKNOWN)==UNKNOWN: key+= (p["hash"],)
        units=get_units(profiles,p)
        for q in extract_questions(p["text"]):
            q.update(paper_id=p["id"], subject=p["subject"], year=p["year"], path=p["path"],
                     paper_hash=p["hash"], unit=match_unit(q["text"],units))
            questions.append(q)
            row=totals[(p["institution"], p["program"],p["semester"],p["subject"],p["code"],q["unit"])]
            row[0]+=1
            if q["marks"] is not None: row[1]+=1; row[2]+=q["marks"]
            else: unknown_marks+=1
            qt=tokens(q["text"])
            if len(qt)<2: continue
            best=None; best_score=0
            for c in groups[key]:
                similarity=jaccard(qt,c["tokens"])
                if similarity>=threshold and similarity>best_score:
                    best,best_score=c,similarity
            if best:
                best["items"].append(q)
            else:
                groups[key].append({"text":q["text"],"tokens":qt,"items":[q]})
    for group in groups.values():
        for c in group:
            count=len({q["paper_hash"] for q in c["items"]})
            if count>=2:
                clusters.append({"text":c["text"],"count":count,"subject":c["items"][0]["subject"],"items":c["items"]})
    clusters.sort(key=lambda c:(-c["count"],c["subject"],c["text"]))
    unit_rows=[{"institution":k[0],"program":k[1],"semester":k[2],"subject":k[3],"code":k[4],"unit":k[5],"questions":v[0],"marked":v[1],"marks":v[2]} for k,v in sorted(totals.items())]
    return {"questions":questions,"clusters":clusters,"units":unit_rows,"unknown_marks":unknown_marks}
