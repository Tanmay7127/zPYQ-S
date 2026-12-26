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
from .engine import FIELDS, UNKNOWN, classify, extract_pdf, destination, sha256, shingles, jaccard, norm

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
            if "pattern" not in {r["name"] for r in cx.execute("PRAGMA table_info(papers)")}:
                cx.execute("ALTER TABLE papers ADD COLUMN pattern TEXT DEFAULT 'Unknown'")
        self.reconcile()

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
        values={k:str(values.get(k,UNKNOWN)).strip() or UNKNOWN for k in FIELDS}
        with self.connect() as cx:
            cx.execute("UPDATE papers SET "+",".join(k+"=?" for k in FIELDS)+",confirmed=? WHERE id=?",(*values.values(),int(confirmed),id))

    def bulk_edit(self,ids,updates,confirmed=False):
        updates={k:str(v).strip() for k,v in updates.items() if k in FIELDS and str(v).strip()}
        with self.connect() as cx:
            for id in ids:
                values=dict(updates)
                if confirmed or values: values["confirmed"]=int(confirmed)
                if values: cx.execute("UPDATE papers SET "+",".join(k+"=?" for k in values)+" WHERE id=?",(*values.values(),id))

    def resuggest(self, ids=None):
        profiles=self.profiles()
        wanted=set(ids) if ids is not None else None
        count=0
        for p in self.all():
            if p["confirmed"] or p["moved"] or p["error"] or (wanted is not None and p["id"] not in wanted): continue
            new=classify(p["text"],p["path"],profiles)
            with self.connect() as cx:
                cx.execute("UPDATE papers SET "+",".join(k+"=?" for k in new)+" WHERE id=?",(*new.values(),p["id"]))
            count+=1
        return count

    def upsert(self,p):
        with self.connect() as cx:
            old=cx.execute("SELECT * FROM papers WHERE path_key=?",(p["path_key"],)).fetchone()
            if old and old["hash"] and old["hash"]==p["hash"]:
                if old["confirmed"]:
                    for k in FIELDS: p[k]=old[k]
                    p["confirmed"]=1
                p["moved"]=old["moved"]
            elif old:
                p["confirmed"]=0; p["moved"]=0
            if old:
                cx.execute("UPDATE papers SET "+",".join(k+"=?" for k in p)+" WHERE id=?",(*p.values(),old["id"]))
            else:
                cx.execute("INSERT INTO papers ("+",".join(p)+") VALUES ("+",".join("?" for _ in p)+")",tuple(p.values()))

    def scan(self,roots,output=None,ocr=True,language="eng",tesseract=None,progress=lambda *args:None,cancelled=lambda:False):
        found=[]; seen=set(); warnings=[]
        out=Path(output).resolve() if output else None
        def onerror(e): warnings.append(str(e))
        for root in roots:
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
        found.sort(key=lambda p:str(p).casefold())
        profiles=self.profiles(); done=0; errors=0
        for i,path in enumerate(found):
            if cancelled(): break
            progress(i,len(found),str(path))
            base=dict(path=canonical(path),path_key=key(path),hash="",text="",pages=0,ocr=0,
                      error="",mtime_ns=0,size=0,scanned=now(),confirmed=0,moved=0)
            try:
                before=path.stat()
                base.update(hash=sha256(path),size=before.st_size,mtime_ns=before.st_mtime_ns)
                t,np,used,issues=extract_pdf(path,ocr,language,tesseract,cancelled)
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
        if not cancelled():
            progress(done,len(found),"Checking exact and near duplicates...")
            self.refresh_duplicates(cancelled)
        return {"found":len(found),"scanned":done,"errors":errors,"warnings":warnings}

    def refresh_duplicates(self,cancelled=lambda:False):
        papers=[p for p in self.all() if p["hash"] and not p["error"] and Path(p["path"]).is_file()]
        exact={}; near={}; texts={}
        for p in papers: exact.setdefault(p["hash"],[]).append(p["id"])
        for p in papers:
            if cancelled(): return
            texts[p["id"]]=shingles(p["text"])
        # Compare distinct hashes only; compare lengths before expensive set overlap.
        for i,p in enumerate(papers):
            if cancelled(): return
            a=texts[p["id"]]
            if not a: continue
            for q in papers[:i]:
                if q["hash"]==p["hash"]: continue
                # Papers from different known years/sessions or types should not be
                # labeled near-duplicates just because questions recur.
                identifiers=("year","session","exam","code")
                if any(p[k] not in ("",UNKNOWN) and q[k] not in ("",UNKNOWN)
                       and norm(p[k])!=norm(q[k]) for k in identifiers): continue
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
    def ready(p):
        return not p["error"] and bool(p["hash"]) and (p["confirmed"] or (p["paper_like"] and p["subject"]!=UNKNOWN and p["year"]!=UNKNOWN and p["confidence"]>=65 and "Verify subject:" not in p["notes"] and "Multiple possible years" not in p["notes"]))

    def journal(self):
        with self.connect() as cx: return [dict(r) for r in cx.execute("SELECT * FROM journal ORDER BY id DESC")]

    def target(self,root,p,reserved=None,known=None):
        root=Path(root).resolve()
        desired=destination(root,p)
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
            candidate=parent/(desired.stem+f" ({i})"+desired.suffix)
            i+=1
        reserved.add(key(candidate))
        return candidate

    def plan(self,ids,root):
        if not root: raise ValueError("Choose a destination library folder.")
        reserved=set(); result=[]
        with self.connect() as cx:
            known={r[0] for r in cx.execute("SELECT path_key FROM papers")}
        blocked={j["paper_id"] for j in self.journal() if j["status"] in ("pending","copied","attention")}
        for id in ids:
            p=self.paper(id)
            if not p: continue
            if p["moved"]: raise ValueError(f"#{id} is already organized; undo first if you need to relocate it.")
            if not self.ready(p): raise ValueError(f"#{id} needs manual verification (or cannot be read).")
            if not Path(p["path"]).is_file(): raise FileNotFoundError(p["path"])
            if id in blocked:
                raise ValueError(f"#{id} has an unresolved journal entry. Inspect History first.")
            t=self.target(root,p,reserved,known)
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
            j=self._entry(batch,p,p["path"],target,"move")
            try: self._transfer(j,p["path"],target,p["hash"]); moved+=1
            except Exception as e: failures.append(f'#{p["id"]}: {e}')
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
        return len(missing)
