"""A run owns one input set. Only the current run can contribute documents or matches."""
from __future__ import annotations

import json
import os
import threading
import time
from dataclasses import asdict, replace
from datetime import datetime
from pathlib import Path
from tempfile import NamedTemporaryFile
from contextlib import nullcontext, suppress

from .files import validate, discover, read_ahead, read_paper, store_copy, digest, engine, linked
from .identify import Paper, pair
from .archive import defaults, prepare, study_year, short_subject
from .acceleration import Reader, available


def load(path, default):
    try:
        return json.loads(path.read_text(encoding='utf-8'))
    except (OSError,ValueError):
        return default


def save(path, data):
    path.parent.mkdir(parents=True,exist_ok=True)
    with NamedTemporaryFile(dir=path.parent,mode='w',encoding='utf-8',delete=False) as stream:
        json.dump(data,stream,ensure_ascii=False)
    try:
        os.replace(stream.name,path)
    finally:
        with suppress(OSError):
            Path(stream.name).unlink()


def paper_id(p):
    return str(p.path)+'|'+p.digest


def fix(p, changes):
    name = changes['subject'].strip()
    if not name or len(name)>100:
        raise ValueError('Enter a subject of up to 100 characters.')
    fields = defaults(changes)
    # Older corrections recorded a calendar year only.
    fixed = replace(p,role='Paper',subject=name,year=str(changes.get('year',p.year)),
                    reason='',partner='')
    for key,value in fields.items():
        if value:
            setattr(fixed,key,value)
    return fixed


def attach(key, paper):
    return replace(paper,path=key.path,digest=key.digest,role='Answer key',partner=str(paper.path))


def record(item,path='',status='Failed',error=''):
    row = asdict(item)
    row.update(study=study_year(item.sem),shortSubject=short_subject(item.subject))
    row.update(path=str(item.path),output=str(path),status=status,error=error)
    return row


class Workspace:
    def __init__(self,home):
        self.home = Path(home)
        self.home.mkdir(parents=True,exist_ok=True)
        self.lock = threading.RLock()
        self.cancel = threading.Event()
        self.ocr = engine()
        self.settings = load(self.home/'preferences.json',dict(sources=[],output='',ocr=True))
        self.previous = load(self.home/'latest.json',{})
        self.fixes = load(self.home/'corrections.json',{})
        self.state = {'running':False,'stage':'idle'}
        self.started = 0
        self.phase_started = 0

    def report(self,**changes):
        with self.lock:
            if 'stage' in changes and changes['stage']!=self.state['stage']:
                self.phase_started = time.monotonic()
            self.state.update(changes)

    def snapshot(self):
        with self.lock:
            gpu_ready = available()
            return dict(self.state,stageSeconds=round(time.monotonic()-self.phase_started,1) if self.state['running'] else 0,
                        elapsed=round(time.monotonic()-self.started,1) if self.state['running'] else self.state.get('elapsed',0),
                        settings=self.settings,hasCPU=bool(self.ocr),hasOCR=bool(self.ocr) or gpu_ready,
                        hasGPU=gpu_ready,last={k:v for k,v in self.previous.items() if k!='rows'})

    def start(self,options):
        with self.lock:
            if self.state['running']:
                raise ValueError('Sorting is already running.')
            roots,root = validate(options['sources'],options['output'])
            prefs = dict(sources=list(map(str,roots)),output=str(root),ocr=bool(options.get('ocr',True)),gpu=bool(options.get('gpu',True)))
            prefs.update(layout='academic',fallback=defaults(options.get('fallback',{})))
            save(self.home/'preferences.json',prefs)
            self.settings = prefs
            self.cancel.clear()
            self.phase_started = self.started = time.monotonic()
            self.state = dict(running=True,stage='finding',detail='Looking for PDFs',total=0,done=0,percent=0)
            worker = threading.Thread(target=self._worker,args=(roots,root),daemon=False)
            worker.start()
            return worker

    def _worker(self,roots,root):
        try:
            result = self._process(roots,root)
            with self.lock:
                if result is not None:
                    save(self.home/'latest.json',result)
                    self.previous = result
                stage = 'cancelled' if result is None or result['cancelled'] else 'complete'
                self.state.update(running=False,stage=stage,elapsed=time.monotonic()-self.started)
        except Exception as exc:
            self.report(running=False,stage='error',detail=str(exc),elapsed=time.monotonic()-self.started)

    def _process(self,roots,root):
        warnings = []
        paths = discover(roots,root,self.cancel,self.report,warnings)
        if self.cancel.is_set():
            return None
        if not paths:
            raise ValueError('No accessible PDFs found. '+warnings[0] if warnings else 'No PDFs found. Choose a folder containing PDF files.')
        root.mkdir(parents=True,exist_ok=True)
        if root.resolve()!=root:
            raise ValueError('The destination changed. Choose it again.')
        total = len(paths)
        items = []
        gpu = self.settings['gpu'] and available()
        enabled = self.settings['ocr'] and (gpu or self.ocr)
        reader = Reader(self.home,self.ocr,gpu,self.report,self.cancel) if enabled else nullcontext('')
        self.report(stage='reading',total=total,cached=0,backend='OCR on demand' if enabled else 'OCR off')
        with reader as ocr:
            for i,(path,prefetched) in enumerate(read_ahead(paths,self.cancel)):
                if self.cancel.is_set():
                    return None
                self.report(detail=path.name,done=i,percent=int(i/total*60))
                p = read_paper(path,ocr,self.report,prefetched)
                correction = self.fixes.get(paper_id(p),{})
                if not p.problem and 'subject' in correction:
                    p = fix(p,correction)
                prepare(p,self.settings['fallback'])
                items.append(p)
        if self.cancel.is_set():
            return None
        self.report(stage='pairing',detail='Checking subjects, dates and answer keys',done=total,percent=60)
        pair(items)
        by_id = {paper_id(p):p for p in items if p.role=='Paper' and not (p.reason or p.problem)}
        for i,p in enumerate(items):
            ref = self.fixes.get(paper_id(p),{}).get('link')
            if ref:
                if ref in by_id:
                    items[i] = attach(p,by_id[ref])
                else:
                    p.reason = 'Selected paper is unavailable'
                    p.partner = ''
        papers = {}
        rows = []
        copied = existing = failed = 0
        self.report(stage='copying',detail='Preparing the destination',done=0,percent=62)
        for i,p in enumerate(sorted(items,key=lambda item:item.role=='Answer key')):
            if self.cancel.is_set():
                break
            self.report(detail=p.path.name)
            try:
                if p.problem:
                    raise ValueError(p.problem)
                if p.reason or p.role=='Other':
                    rows.append(record(p,status='Excluded' if p.role=='Other' else 'Review'))
                    self.report(done=i+1,percent=62+int((i+1)/total*38))
                    continue
                partner = None
                if p.partner:
                    partner,expected = papers.get(p.partner,(None,None))
                    if not partner or linked(partner) or digest(partner)!=expected:
                        raise ValueError('The matching paper could not be verified. Run again.')
                target,status = store_copy(root,p,partner)
                if p.role=='Paper' and not p.reason:
                    papers[str(p.path)] = (target,p.digest)
                rows.append(record(p,target,status))
                copied += status=='Copied'
                existing += status=='Existing'
            except (OSError,ValueError) as exc:
                failed += 1
                rows.append(record(p,error=str(exc)))
            self.report(done=i+1,percent=62+int((i+1)/total*38),copied=copied,existing=existing,failed=failed)
        if not rows:
            return None
        result = dict(layout='academic',fallback=self.settings['fallback'],total=total,output=str(root),rows=rows,finished=datetime.now().isoformat(timespec='seconds'),
                      cached=self.state.get('cached',0),gpuWarning=self.state.get('gpuWarning',''),
                      cancelled=len(rows)<total,warnings=warnings[:30],warningCount=len(warnings))
        return self._summarize(result)

    @staticmethod
    def _summarize(result):
        rows = result['rows']
        result.update(processed=len(rows),copied=sum(r['status']=='Copied' for r in rows),
                      existing=sum(r['status']=='Existing' for r in rows),
                      failed=sum(bool(r['error']) for r in rows),
                      review=sum(bool(r['error'] or r['reason'] and r['role']!='Other') for r in rows),
                      paired=sum(bool(r['partner'] and r['output'] and not r['reason']) for r in rows),
                      other=sum(r['role']=='Other' and not r['error'] for r in rows))
        return result

    def row(self,index):
        rows = self.previous.get('rows',[])
        if type(index)!=int or not 0<=index<len(rows):
            raise ValueError('This result is no longer available.')
        return rows[index]

    def resolve(self,options):
        with self.lock:
            if self.state['running']:
                raise ValueError('Wait for sorting to finish.')
            index = options['index']
            if self.previous.get('layout')!='academic':
                raise ValueError('Run Organize PDFs once to switch to the academic year layout.')
            old = self.row(index)
            if old['error'] or not old['reason'] or old['role']=='Other':
                raise ValueError('Only unresolved PDFs can be filed here.')
            p = Paper(Path(old['path']),digest=old['digest'],code=old['code'],session=old['session'],year=old['year'],
                      exam=old['exam'],variant=old['variant'])
            partner = None
            root = Path(self.previous['output'])
            if root.resolve()!=root:
                raise ValueError('The destination changed. Run again.')
            if 'link' in options:
                q = self.row(options['link'])
                partner = Path(q['output'])
                if (q['role']!='Paper' or q['reason'] or q['error'] or not partner.is_relative_to(root)
                    or partner.resolve()!=partner or digest(partner)!=q['digest']):
                    raise ValueError('Please choose an available question paper.')
                paper = Paper(**{k:q[k] for k in Paper.__dataclass_fields__})
                corrected = attach(p,paper)
                correction = dict(link=paper_id(paper))
            else:
                corrected = fix(p,options)
                prepare(corrected,self.previous.get('fallback',defaults({})))
                if corrected.reason:
                    raise ValueError(corrected.reason)
                correction = dict(subject=corrected.subject,sem=corrected.sem,year=corrected.year,
                                  academic=corrected.academic,branch=corrected.branch,exam=corrected.exam)
            target,status = store_copy(root,corrected,partner)
            self.fixes[paper_id(p)] = correction
            save(self.home/'corrections.json',self.fixes)
            self.previous['rows'][index] = record(corrected,target,status)
            self._summarize(self.previous)
            save(self.home/'latest.json',self.previous)
            return str(target)
