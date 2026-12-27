"""Persistent local catalog and recoverable, non-overwriting file moves."""
from __future__ import annotations
import csv
import json
import os
import shutil
import sqlite3
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from .engine import (FIELDS, UNKNOWN, classify, extract_pdf, destination, sha256, shingles, jaccard, norm,
                     QUESTION_PAPER, ANSWER_KEY, OTHER, DOCUMENT_TYPES, document_kind, detect_paper_set,
                     pair_evidence, prepare_pair, answer_destination)

def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")

def data_dir():
    base=Path(os.environ["LOCALAPPDATA"]) if os.environ.get("LOCALAPPDATA") else Path.home()/".local"/"share"
    return base/"PYQVault"

def canonical(p): return str(Path(p).resolve())
def key(p): return os.path.normcase(canonical(p))

class Catalog:
    def __init__(self, db=None):
        self.db=Path(db or data_dir()/"catalog.sqlite3")
        self.db.parent.mkdir(parents=True,exist_ok=True)
        with self.connect() as cx:
            cx.executescript("""
            CREATE TABLE IF NOT EXISTS papers (
                id INTEGER PRIMARY KEY, path TEXT NOT NULL UNIQUE, path_key TEXT NOT NULL UNIQUE,
                hash TEXT NOT NULL DEFAULT '', text TEXT NOT NULL DEFAULT '', pages INTEGER DEFAULT 0,
                institution TEXT DEFAULT 'Unknown', program TEXT DEFAULT 'Unknown', semester TEXT DEFAULT 'Unknown',
                subject TEXT DEFAULT 'Unknown', code TEXT DEFAULT 'Unknown', year TEXT DEFAULT 'Unknown',
                session TEXT DEFAULT 'Unknown', exam TEXT DEFAULT 'Unknown', pattern TEXT DEFAULT 'Unknown',
                confidence INTEGER DEFAULT 0, paper_like INTEGER DEFAULT 0, notes TEXT DEFAULT '',
                ocr INTEGER DEFAULT 0, confirmed INTEGER DEFAULT 0, error TEXT DEFAULT '',
                duplicate TEXT DEFAULT '', moved INTEGER DEFAULT 0, mtime_ns INTEGER DEFAULT 0, size INTEGER DEFAULT 0,
                scanned TEXT DEFAULT ''
            );
            CREATE INDEX IF NOT EXISTS paper_hash ON papers(hash);
            CREATE TABLE IF NOT EXISTS profiles (id INTEGER PRIMARY KEY, data TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS journal (
                id INTEGER PRIMARY KEY, batch TEXT NOT NULL, paper_id INTEGER NOT NULL,
                source TEXT NOT NULL, target TEXT NOT NULL, hash TEXT NOT NULL,
                kind TEXT NOT NULL, status TEXT NOT NULL, created TEXT NOT NULL, message TEXT DEFAULT '',
                ref INTEGER
            );
            CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, val TEXT);
            """)
            # Additive migration: preserve all existing reviewed metadata, paths and move history.
            columns={r["name"] for r in cx.execute("PRAGMA table_info(papers)")}
            additions={
                "pattern":"TEXT DEFAULT 'Unknown'", "paper_set":"TEXT DEFAULT 'Unknown'",
                "document_type":"TEXT DEFAULT 'Other'", "type_locked":"INTEGER DEFAULT 0",
                "original_path":"TEXT DEFAULT ''", "paired_paper_id":"INTEGER",
                "pair_mode":"TEXT DEFAULT 'auto'", "pair_note":"TEXT DEFAULT ''"
            }
            for name,decl in additions.items():
                if name not in columns: cx.execute(f"ALTER TABLE papers ADD COLUMN {name} {decl}")
            if "document_type" not in columns:
                for p in cx.execute("SELECT * FROM papers").fetchall():
                    first=cx.execute("SELECT source FROM journal WHERE paper_id=? AND kind='move' ORDER BY id LIMIT 1",(p["id"],)).fetchone()
                    original=first["source"] if first else p["path"]
                    kind=document_kind(p["text"],original,bool(p["paper_like"]))
                    paper_set=detect_paper_set("\n".join(p["text"].splitlines()[:30]),Path(original).stem)
                    cx.execute("UPDATE papers SET document_type=?,paper_like=?,paper_set=?,original_path=? WHERE id=?",
                               (kind,int(kind==QUESTION_PAPER),paper_set,original,p["id"]))
        self.reconcile()
        self.refresh_pairs()

    @contextmanager
    def connect(self):
        cx=sqlite3.connect(self.db,timeout=30)
        cx.row_factory=sqlite3.Row
        cx.execute("PRAGMA busy_timeout=30000")
        try:
            with cx: yield cx
        finally: cx.close()

    def all(self):
        with self.connect() as cx:
            return [dict(r) for r in cx.execute("SELECT * FROM papers ORDER BY subject,year,path")]
    def paper(self,id):
        with self.connect() as cx:
            r=cx.execute("SELECT * FROM papers WHERE id=?",(id,)).fetchone()
            return dict(r) if r else None
    def profiles(self):
        with self.connect() as cx:
            return [dict(json.loads(r["data"]),id=r["id"]) for r in cx.execute("SELECT * FROM profiles ORDER BY id")]
    def save_profile(self,p):
        p=dict(p); id=p.pop("id",None)
        if not isinstance(p.get("subject"),str) or not p["subject"].strip():
            raise ValueError("Enter a subject name.")
        for k in ("subject","institution","program","semester","code"):
            if k in p and not isinstance(p[k],str): p[k]=str(p[k])
        if not isinstance(p.get("aliases",[]),list) or any(not isinstance(v,str) for v in p.get("aliases",[])):
            raise ValueError("Aliases must be a list of strings.")
        if not isinstance(p.get("units",{}),dict) or any(not isinstance(k,str) or not isinstance(v,list) or any(not isinstance(a,str) for a in v) for k,v in p.get("units",{}).items()):
            raise ValueError("Units must map unit names to lists of keyword strings.")
        with self.connect() as cx:
            if id: cx.execute("UPDATE profiles SET data=? WHERE id=?",(json.dumps(p,ensure_ascii=False),id))
            else: cx.execute("INSERT INTO profiles(data) VALUES (?)",(json.dumps(p,ensure_ascii=False),))
    def delete_profile(self,id):
        with self.connect() as cx: cx.execute("DELETE FROM profiles WHERE id=?",(id,))
    def setting(self,k,default=""):
        with self.connect() as cx:
            r=cx.execute("SELECT val FROM settings WHERE key=?",(k,)).fetchone()
            return r[0] if r else default
    def set_setting(self,k,val):
        with self.connect() as cx: cx.execute("INSERT INTO settings VALUES (?,?) ON CONFLICT(key) DO UPDATE SET val=excluded.val",(k,str(val)))

    def edit(self,id,values,confirmed=True):
        prior=self.paper(id)
        if not prior: raise ValueError("PDF is no longer in the catalog.")
        kind=values.get("document_type")
        if kind is not None and kind not in DOCUMENT_TYPES: raise ValueError("Invalid document type.")
        values={k:str(values.get(k,prior[k])).strip() or UNKNOWN for k in FIELDS}
        if kind is not None:
            values.update(document_type=kind,paper_like=int(kind==QUESTION_PAPER),type_locked=1)
        with self.connect() as cx:
            cx.execute("UPDATE papers SET "+",".join(k+"=?" for k in values)+",confirmed=? WHERE id=?",(*values.values(),int(confirmed),id))
            if kind is not None and kind!=prior["document_type"]:
                cx.execute("UPDATE papers SET paired_paper_id=NULL,pair_mode='auto',pair_note='' WHERE id=?",(id,))
                cx.execute("UPDATE papers SET paired_paper_id=NULL WHERE paired_paper_id=?",(id,))
        if kind is not None and kind!=prior["document_type"]: self.refresh_duplicates()
        self.refresh_pairs()

    def bulk_edit(self,ids,updates,confirmed=False):
        updates={k:str(v).strip() for k,v in updates.items() if k in FIELDS and str(v).strip()}
        with self.connect() as cx:
            for id in ids:
                values=dict(updates)
                if confirmed or values: values["confirmed"]=int(confirmed)
                if values: cx.execute("UPDATE papers SET "+",".join(k+"=?" for k in values)+" WHERE id=?",(*values.values(),id))
        self.refresh_pairs()

    def resuggest(self, ids=None, progress=lambda *args:None):
        profiles=self.profiles()
        wanted=set(ids) if ids is not None else None
        count=0
        records=self.all()
        for i,p in enumerate(records):
            progress(i,len(records),"Reclassifying · "+Path(p["path"]).name)
            if p["confirmed"] or p["moved"] or p["error"] or (wanted is not None and p["id"] not in wanted): continue
            new=classify(p["text"],p["original_path"] or p["path"],profiles)
            if p["type_locked"]:
                new.update(document_type=p["document_type"],paper_like=p["paper_like"])
            with self.connect() as cx:
                cx.execute("UPDATE papers SET "+",".join(k+"=?" for k in new)+" WHERE id=?",(*new.values(),p["id"]))
            count+=1
        progress(len(records),0,"Checking duplicates and matching keys…")
        self.refresh_duplicates()
        self.refresh_pairs()
        return count

    def upsert(self,p):
        with self.connect() as cx:
            old=cx.execute("SELECT * FROM papers WHERE path_key=?",(p["path_key"],)).fetchone()
            if old and old["hash"] and old["hash"]==p["hash"]:
                if old["confirmed"]:
                    for k in FIELDS: p[k]=old[k]
                    p["confirmed"]=1
                p["moved"]=old["moved"]
                p["original_path"]=old["original_path"] or p["path"]
                if old["type_locked"]:
                    p.update(document_type=old["document_type"],paper_like=old["paper_like"])
            elif old:
                p.update(confirmed=0,moved=0,type_locked=0,original_path=p["path"],paired_paper_id=None,pair_mode="auto",pair_note="")
                # A manual link to replaced content must be reviewed again.
                cx.execute("UPDATE papers SET paired_paper_id=NULL WHERE paired_paper_id=?",(old["id"],))
            else:
                p["original_path"]=p["path"]
            if old:
                cx.execute("UPDATE papers SET "+",".join(k+"=?" for k in p)+" WHERE id=?",(*p.values(),old["id"]))
            else:
                cx.execute("INSERT INTO papers ("+",".join(p)+") VALUES ("+",".join("?" for _ in p)+")",tuple(p.values()))

    def scan(self,roots,output=None,ocr=True,language="eng",tesseract=None,progress=lambda *args:None,cancelled=lambda:False):
        found=[]; seen=set(); warnings=[]
        out=Path(output).resolve() if output else None
        def onerror(e): warnings.append(str(e))
        progress(0,0,"Discovering PDF files…")
        for root in roots:
            if cancelled(): break
            root=Path(root).resolve()
            if not root.is_dir(): warnings.append(f"Folder unavailable: {root}"); continue
            if out and root.is_relative_to(out):
                warnings.append(f"Skipped input inside destination: {root}"); continue
            for folder, dirs, files in os.walk(root,followlinks=False,onerror=onerror):
                if cancelled(): break
                dirs[:]=[d for d in dirs if not (Path(folder)/d).is_symlink() and not (out and (Path(folder)/d).resolve().is_relative_to(out))]
                for file in files:
                    p=Path(folder)/file
                    if p.suffix.lower()!=".pdf" or p.is_symlink(): continue
                    if key(p) not in seen:
                        found.append(p); seen.add(key(p))
                        if len(found)%50==0: progress(0,0,f"Discovering PDF files… {len(found):,} found so far")
        found.sort(key=lambda p:str(p).casefold())
        profiles=self.profiles(); done=0; errors=0
        for i,path in enumerate(found):
            if cancelled(): break
            progress(done,len(found),f"Reading {path.name}")
            base=dict(path=canonical(path),path_key=key(path),hash="",text="",pages=0,ocr=0,
                      error="",mtime_ns=0,size=0,scanned=now(),confirmed=0,moved=0)
            try:
                before=path.stat()
                base.update(hash=sha256(path),size=before.st_size,mtime_ns=before.st_mtime_ns)
                def page_status(page,total,stage):
                    progress(done,len(found),f"{stage} {page}/{total} · {path.name}")
                t,np,used,issues=extract_pdf(path,ocr,language,tesseract,cancelled,page_status)
                if cancelled(): raise InterruptedError("Scan cancelled")
                after=path.stat()
                if (before.st_size,before.st_mtime_ns)!=(after.st_size,after.st_mtime_ns):
                    raise ValueError("File changed while scanning; scan again.")
                base.update(text=t,pages=np,ocr=int(used))
                meta=classify(t,path,profiles)
                meta["notes"]=" ".join([meta["notes"],*issues]).strip()
            except InterruptedError: break
            except Exception as e:
                errors+=1
                meta=classify("",path,profiles)
                base["error"]=str(e)
            self.upsert(base|meta); done+=1
            progress(done,len(found),f"Processed {path.name}")
        if not cancelled():
            progress(done,0,"Checking exact and near duplicates…")
            self.refresh_duplicates(cancelled)
            if not cancelled():
                progress(done,0,"Matching answer keys to question papers…")
                self.refresh_pairs(cancelled)
        return {"found":len(found),"scanned":done,"errors":errors,"warnings":warnings,"cancelled":bool(cancelled())}

    def refresh_duplicates(self,cancelled=lambda:False):
        papers=[p for p in self.all() if p["hash"] and not p["error"] and Path(p["path"]).is_file()]
        exact={}; near={}; texts={}
        for p in papers: exact.setdefault(p["hash"],[]).append(p["id"])
        for p in papers:
            if cancelled(): return
            texts[p["id"]]=shingles(p["text"])
        # Compare normalized identity fields once, rather than millions of regex calls.
        identifiers=("year","session","exam","code","paper_set")
        identities={p["id"]:tuple(norm(p[k]) if p[k] not in ("",UNKNOWN) else "" for k in identifiers) for p in papers}
        # Compare distinct hashes only; compare lengths before expensive set overlap.
        for i,p in enumerate(papers):
            if cancelled(): return
            a=texts[p["id"]]
            if not a: continue
            for q in papers[:i]:
                if q["hash"]==p["hash"]: continue
                if q["document_type"]!=p["document_type"]: continue
                # Papers from different known years/sessions or types should not be
                # labeled near-duplicates just because questions recur.
                if any(a and b and a!=b for a,b in zip(identities[p["id"]],identities[q["id"]])): continue
                b=texts[q["id"]]
                if not b or min(len(a),len(b))/max(len(a),len(b))<.9: continue
                if jaccard(a,b)>=.9:
                    near.setdefault(p["id"],[]).append(q["id"])
                    near.setdefault(q["id"],[]).append(p["id"])
        with self.connect() as cx:
            cx.execute("UPDATE papers SET duplicate=''")
            for p in papers:
                e=[str(x) for x in exact[p["hash"]] if x!=p["id"]]
                n=[str(x) for x in near.get(p["id"],[])]
                msg="; ".join(x for x in ["Exact matches #"+", #".join(e) if e else "",
                                            "Near matches #"+", #".join(n) if n else ""] if x)
                cx.execute("UPDATE papers SET duplicate=? WHERE id=?",(msg,p["id"]))

    @staticmethod
    def readable(p):
        return bool(p and not p["error"] and p["hash"] and Path(p["path"]).is_file())

    def refresh_pairs(self,cancelled=lambda:False):
        """Persist conservative automatic matches; explicit manual links take priority."""
        rows=self.all()
        questions={p["id"]:p for p in rows if p["document_type"]==QUESTION_PAPER and self.readable(p)}
        updates=[]
        prepared={qid:prepare_pair(q) for qid,q in questions.items()}
        question_cache={}
        for p in rows:
            if cancelled(): return
            if p["document_type"]!=ANSWER_KEY:
                if p["paired_paper_id"] is not None or p["pair_note"]:
                    updates.append((None,"",p["id"]))
                continue
            linked=None
            if not self.readable(p):
                note="Answer key missing or unreadable."
                if p["pair_mode"]=="manual": linked=p["paired_paper_id"]
            elif p["pair_mode"]=="manual":
                linked=p["paired_paper_id"]
                note="Manually paired." if linked in questions else "Manual pairing unavailable; review again."
            elif p["pair_mode"]=="unpaired":
                note="Manual hold; automatic pairing disabled."
            elif not p["confirmed"] and any(flag in p["notes"] for flag in ("Multiple possible years","Verify course code:","Verify subject: header and explicit archive filename disagree.")):
                note="Conflicting key metadata; confirm or pair manually."
            else:
                candidates=[]
                a_prepared=prepare_pair(p)
                for q in questions.values():
                    if cancelled(): return
                    ev=pair_evidence(p,q,a_prepared,prepared[q["id"]],question_cache)
                    if ev: candidates.append((ev[0],ev[1],ev[2],q["id"]))
                candidates.sort(key=lambda x:(x[0],x[1]),reverse=True)
                if not candidates:
                    note="No matching question paper found."
                else:
                    strong,score,reason,qid=candidates[0]
                    distinctive=("matching filename" in reason or "matching question texts" in reason)
                    if strong and (len(candidates)==1 or
                        (distinctive and score-candidates[1][1]>=25)):
                        linked=qid; note="Automatic match: "+reason+"."
                    else:
                        ids=", ".join("#"+str(c[3]) for c in candidates[:8])
                        note=f"Match needs review ({ids})."
            if (p["paired_paper_id"],p["pair_note"])!=(linked,note):
                updates.append((linked,note,p["id"]))
        if updates and not cancelled():
            with self.connect() as cx:
                cx.executemany("UPDATE papers SET paired_paper_id=?,pair_note=? WHERE id=?",updates)

    def set_pair(self,key_id,paper_id=None,mode="manual"):
        """Manually link, hold unpaired, or restore automatic matching."""
        p=self.paper(key_id)
        if not p or p["document_type"]!=ANSWER_KEY: raise ValueError("Select an answer-key document.")
        if mode not in ("manual","auto","unpaired"): raise ValueError("Invalid pairing mode.")
        if mode=="manual":
            q=self.paper(paper_id)
            if not self.readable(p) or not self.readable(q) or q["document_type"]!=QUESTION_PAPER:
                raise ValueError("Both the answer key and selected question paper must be readable catalog PDFs.")
        else: paper_id=None
        with self.connect() as cx:
            cx.execute("UPDATE papers SET pair_mode=?,paired_paper_id=?,pair_note='' WHERE id=?",(mode,paper_id,key_id))
        self.refresh_pairs()

    def answer_keys(self,paper_id):
        return [p for p in self.all() if p["document_type"]==ANSWER_KEY and
                p["paired_paper_id"]==paper_id and self.readable(p)]

    @staticmethod
    def is_known_other(p):
        return (p.get("document_type")==OTHER and not p.get("error") and not p.get("confirmed")
                and ("Non-PYQ document:" in p["notes"] or p.get("type_locked")))

    @staticmethod
    def review_reason(p):
        if p["error"] or not p["hash"]: return "Read error"
        if p.get("document_type")==ANSWER_KEY:
            if p.get("paired_paper_id") is None or not p.get("pair_note","").startswith(("Automatic match:","Manually paired.")):
                return "Unpaired key"
            return ""
        if p["confirmed"]: return ""
        if Catalog.is_known_other(p): return "Other PDFs"
        notes=p["notes"]
        if "No text extracted" in notes: return "Needs OCR"
        if not p["paper_like"]: return "Unclear type"
        if "Multiple possible years" in notes: return "Conflicting years"
        if p["year"] in ("",UNKNOWN): return "Missing year"
        if p["subject"] in ("",UNKNOWN): return "Missing subject"
        if "Verify course code:" in notes: return "Conflicting course code"
        if "Verify subject:" in notes or "equally plausible" in notes: return "Unclear subject"
        trusted=any(signal in notes for signal in ("Subject from labeled field.","Subject from matching profile.","Inferred subject:"))
        if p["confidence"]<65 and not trusted: return "Limited evidence"
        return ""

    @staticmethod
    def ready(p):
        return not Catalog.review_reason(p)

    @staticmethod
    def status(p,rows):
        if not Path(p["path"]).is_file(): return "Missing"
        if p["error"]: return "Read error"
        if p["moved"]: return "Organized"
        if Catalog.is_known_other(p): return "Other PDFs"
        if not Catalog.ready(p): return "Review"
        if p["document_type"]==ANSWER_KEY:
            q=rows.get(p["paired_paper_id"])
            if not Catalog.readable(q) or not (q["moved"] or Catalog.ready(q)): return "Review"
        return "Ready"

    def journal(self):
        with self.connect() as cx: return [dict(r) for r in cx.execute("SELECT * FROM journal ORDER BY id DESC")]

    def target(self,root,p,reserved=None,known=None,desired=None):
        root=Path(root).resolve()
        desired=Path(desired) if desired is not None else destination(root,p)
        parent=desired.parent.resolve()
        if not parent.is_relative_to(root):
            raise ValueError("Destination subfolder points outside the selected library.")
        reserved=reserved if reserved is not None else set()
        if known is None:
            with self.connect() as cx:
                known={x[0] for x in cx.execute("SELECT path_key FROM papers")}
        known=known-{p["path_key"]}
        candidate=parent/desired.name
        i=2
        while os.path.lexists(candidate) or key(candidate) in reserved or key(candidate) in known:
            if key(candidate)==p["path_key"]: return candidate
            if p["document_type"]==QUESTION_PAPER and desired.stem.endswith(" - Question Paper"):
                stem=desired.stem.removesuffix(" - Question Paper")+f" ({i}) - Question Paper"
            else: stem=desired.stem+f" ({i})"
            candidate=parent/(stem+desired.suffix)
            i+=1
        reserved.add(key(candidate))
        return candidate

    def plan(self,ids,root):
        if not root: raise ValueError("Choose a destination library folder.")
        self.refresh_pairs()
        root=Path(root).resolve()
        rows={p["id"]:p for p in self.all()}
        selected=list(dict.fromkeys(id for id in ids if id in rows))
        # Expand question-paper selections to nonduplicate, paired keys (even if hidden by a filter).
        for id in selected[:]:
            p=rows[id]
            if p["document_type"]==QUESTION_PAPER:
                selected.extend(k["id"] for k in rows.values() if k["document_type"]==ANSWER_KEY
                    and k["paired_paper_id"]==id and not k["moved"] and not k["duplicate"]
                    and self.ready(k) and self.readable(k) and k["id"] not in selected)
        # An answer-key-only selection also needs its not-yet-organized question paper.
        for id in selected[:]:
            p=rows[id]
            if p["document_type"]!=ANSWER_KEY: continue
            q=rows.get(p["paired_paper_id"])
            if not self.ready(p) or not self.readable(q) or q["document_type"]!=QUESTION_PAPER:
                raise ValueError(f"Answer key #{id} needs a verified pairing to a readable question paper.")
            if not q["moved"] and q["id"] not in selected:
                if q["duplicate"] or not self.ready(q):
                    raise ValueError(f"Review question paper #{q['id']} and select it explicitly with answer key #{id}.")
                selected.append(q["id"])
        selected.sort(key=lambda id:rows[id]["document_type"]==ANSWER_KEY)
        reserved=set(); result=[]; paper_targets={}
        with self.connect() as cx:
            known={r[0] for r in cx.execute("SELECT path_key FROM papers")}
        blocked={j["paper_id"] for j in self.journal() if j["status"] in ("pending","copied","attention")}
        for id in selected:
            p=rows[id]
            if p["moved"]:
                if p["document_type"]==QUESTION_PAPER and any(rows[k]["paired_paper_id"]==id and not rows[k]["moved"] for k in selected):
                    paper_targets[id]=Path(p["path"])
                    continue
                raise ValueError(f"#{id} is already organized; undo first if you need to relocate it.")
            if not self.ready(p): raise ValueError(f"#{id} needs manual verification (or cannot be read).")
            if not Path(p["path"]).is_file(): raise FileNotFoundError(p["path"])
            if id in blocked:
                raise ValueError(f"#{id} has an unresolved journal entry. Inspect History first.")
            desired=None
            if p["document_type"]==ANSWER_KEY:
                q=rows[p["paired_paper_id"]]
                if q["id"] in blocked: raise ValueError(f"Question paper #{q['id']} has unresolved move history.")
                paper_path=paper_targets.get(q["id"],Path(q["path"]) if q["moved"] else None)
                if paper_path is None or not paper_path.resolve().is_relative_to(root):
                    raise ValueError(f"Question paper #{q['id']} must be in the selected destination library.")
                desired=answer_destination(paper_path)
                p=p|{"paired_target":str(paper_path),"paired_hash":q["hash"]}
            t=self.target(root,p,reserved,known,desired)
            if p["document_type"]==QUESTION_PAPER: paper_targets[id]=t
            if key(t)==p["path_key"]: continue
            result.append((p,str(t)))
        return result

    def _entry(self,batch,p,source,target,kind,ref=None):
        with self.connect() as cx:
            cur=cx.execute("INSERT INTO journal(batch,paper_id,source,target,hash,kind,status,created,ref) VALUES(?,?,?,?,?,?,?,?,?)",
                           (batch,p["id"],source,target,p["hash"],kind,"pending",now(),ref))
            return cur.lastrowid

    def _status(self,j,status,message=""):
        with self.connect() as cx: cx.execute("UPDATE journal SET status=?,message=? WHERE id=?",(status,message,j))

    def _complete(self,j):
        with self.connect() as cx:
            row=cx.execute("SELECT * FROM journal WHERE id=?",(j,)).fetchone()
            cx.execute("UPDATE papers SET path=?,path_key=?,moved=? WHERE id=?",
                       (row["target"],key(row["target"]),int(row["kind"]=="move"),row["paper_id"]))
            cx.execute("UPDATE journal SET status='done',message='' WHERE id=?",(j,))
            if row["kind"]=="undo" and row["ref"]:
                cx.execute("UPDATE journal SET status='undone' WHERE id=? AND status='done'",(row["ref"],))

    def _transfer(self,j,source,target,expected):
        """Destination creation is exclusive. Keep source until verified copy is durable."""
        src,dst=Path(source),Path(target)
        created=False; copied=False
        try:
            if src.is_symlink() or not src.is_file(): raise FileNotFoundError(str(src))
            if sha256(src)!=expected: raise ValueError("Source contents changed after scan; rescan before moving.")
            dst.parent.mkdir(parents=True,exist_ok=True)
            if dst.parent.resolve()!=dst.parent: raise ValueError("Destination parent changed; retry after checking folders.")
            with src.open("rb") as fin, dst.open("xb") as fout:
                created=True
                shutil.copyfileobj(fin,fout,length=1024*1024)
                fout.flush(); os.fsync(fout.fileno())
            if sha256(dst)!=expected: raise IOError("Destination verification failed.")
            # Copy timestamps/permissions best-effort; content validation above.
            try: shutil.copystat(src,dst)
            except OSError: pass
            self._status(j,"copied")
            copied=True
            if sha256(src)!=expected: raise ValueError("Source changed during move; both files retained.")
            src.unlink()
            self._complete(j)
        except Exception as exc:
            # Do not remove a valid copy after journal reaches copied, even on a later DB error.
            if created and not copied and src.exists():
                try: dst.unlink()
                except OSError: pass
            if not src.exists() and dst.is_file():
                self._status(j,"attention",str(exc)+"; check destination, then reconcile.")
            elif copied:
                self._status(j,"attention",str(exc)+"; both files may remain.")
            elif created and dst.exists():
                self._status(j,"attention",str(exc)+"; partial destination may remain.")
            else:
                self._status(j,"failed",str(exc))
            raise

    def move(self,plan,progress=lambda *args:None):
        batch=uuid.uuid4().hex; failures=[]; moved=0
        for i,(p,target) in enumerate(plan):
            progress(i,len(plan),p["path"])
            if p["document_type"]==ANSWER_KEY:
                try:
                    q=self.paper(p["paired_paper_id"])
                    if (not q or q["document_type"]!=QUESTION_PAPER or key(q["path"])!=key(p["paired_target"])
                        or q["hash"]!=p["paired_hash"] or sha256(q["path"])!=p["paired_hash"]):
                        raise ValueError("Matching question paper was not moved successfully or changed; answer key left in place.")
                except Exception as e:
                    failures.append(f'#{p["id"]}: {e}'); continue
            j=self._entry(batch,p,p["path"],target,"move")
            try: self._transfer(j,p["path"],target,p["hash"]); moved+=1
            except Exception as e: failures.append(f'#{p["id"]}: {e}')
        self.refresh_pairs()
        return moved,failures

    def undo_batch(self,batch,progress=lambda *args:None):
        rows=[r for r in self.journal() if r["batch"]==batch and r["kind"]=="move" and r["status"]=="done"]
        failures=[]; count=0; undo_batch=uuid.uuid4().hex
        for i,r in enumerate(rows):
            progress(i,len(rows),r["target"])
            p=self.paper(r["paper_id"])
            if not p or key(p["path"])!=key(r["target"]) or p["hash"]!=r["hash"]:
                failures.append(f'#{r["paper_id"]}: catalog no longer matches this move.'); continue
            if os.path.lexists(r["source"]) or any(x["path_key"]==key(r["source"]) and x["id"]!=p["id"] for x in self.all()):
                failures.append(f'#{r["paper_id"]}: original path occupied; nothing overwritten.'); continue
            if not Path(r["target"]).is_file():
                failures.append(f'#{r["paper_id"]}: organized PDF missing.'); continue
            j=self._entry(undo_batch,p,r["target"],r["source"],"undo",r["id"])
            try: self._transfer(j,r["target"],r["source"],r["hash"]); count+=1
            except Exception as e: failures.append(f'#{r["paper_id"]}: {e}')
        self.refresh_pairs()
        return count,failures

    def reconcile(self):
        """Never delete anything during recovery. Repair unambiguous completed moves."""
        for r in self.journal():
            if r["status"] not in ("pending","copied","attention"): continue
            src,dst=Path(r["source"]),Path(r["target"])
            try:
                if not src.exists() and dst.is_file() and sha256(dst)==r["hash"]:
                    self._complete(r["id"])
                elif src.is_file() and not dst.exists() and sha256(src)==r["hash"]:
                    self._status(r["id"],"failed","Source intact; no destination. Safe to retry.")
                else:
                    self._status(r["id"],"attention","Ambiguous or changed file(s). Inspect both paths; recovery will not delete either.")
            except Exception as e:
                self._status(r["id"],"attention",str(e))

    def remove_missing(self):
        # Only catalog records; never delete file contents or rows with outstanding journal history.
        with self.connect() as cx:
            ids={r["paper_id"] for r in self.journal()}
            missing=[p["id"] for p in self.all() if p["id"] not in ids and not Path(p["path"]).is_file()]
            cx.executemany("DELETE FROM papers WHERE id=?",[(x,) for x in missing])
        self.refresh_pairs()
        return len(missing)
