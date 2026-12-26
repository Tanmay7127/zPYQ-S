"""Export reviewable inventories, analysis workbooks and merged PDFs."""
from pathlib import Path
import re
import os
import tempfile
import fitz
from openpyxl import Workbook
from openpyxl.styles import PatternFill, Font, Alignment
from openpyxl.utils import get_column_letter
from .engine import FIELDS

def cell_value(value):
    # Prevent untrusted PDF text from becoming formulas on opening in Excel.
    if isinstance(value,str):
        value=re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", value)
    if isinstance(value,str) and value.startswith(("=","+","-","@","\t","\r")):
        value="'"+value
    return value[:32767] if isinstance(value,str) else value

def sheet(wb,name,headers,rows,widths=None):
    ws=wb.create_sheet(name)
    ws.append(headers)
    counts=[len(h) for h in headers]
    for row in rows:
        row=[cell_value(x) for x in row]
        ws.append(row)
        for i,x in enumerate(row): counts[i]=max(counts[i],min(70,len(str(x or ""))))
    for c in ws[1]:
        c.fill=PatternFill("solid",fgColor="163046")
        c.font=Font(color="FFFFFF",bold=True)
    ws.freeze_panes="A2"
    ws.auto_filter.ref=ws.dimensions
    for i,c in enumerate(counts,1):
        ws.column_dimensions[get_column_letter(i)].width = widths[i-1] if widths else max(12,min(65,c+2))
    return ws

def inventory(path,papers):
    wb=Workbook(); wb.remove(wb.active)
    keys=["id",*FIELDS,"document_type","paired_paper_id","pair_mode","pair_note","pages","confidence","confirmed","paper_like","ocr","duplicate","error","notes","moved","path","hash"]
    sheet(wb,"PDF inventory",[k.replace("_"," ").title() for k in keys],([p.get(k) for k in keys] for p in papers))
    wb.save(path)

def analysis_workbook(path,result):
    wb=Workbook(); wb.remove(wb.active)
    sheet(wb,"Read me",["Measure","Meaning"],[
        ["Repetition","Distinct SHA-256 paper contents within matching subject and academic metadata; lexical similarity, not semantic equivalence."],
        ["Marks","Only parsed explicit marks; blanks mean unknown. OR alternatives may inflate totals; these are not guaranteed possible marks."],
        ["Units","Topic keyword matches from your profiles; unmapped questions remain unmapped."],
        ["Questions without marks",result["unknown_marks"]],
    ],[32,90])
    sheet(wb,"Repeated questions",["Subject","Distinct papers","Question (representative)","Occurrences and sources"],(
        [c["subject"],c["count"],c["text"],"\n".join(f'{q["year"]}: Q{q["number"]}, page {q["page"]} — {q["path"]}' for q in c["items"])]
        for c in result["clusters"]),[28,18,65,80])
    sheet(wb,"Unit marks",["Institution","Program","Semester","Subject","Code","Unit","Questions","With explicit marks","Sum of explicit marks"],(
        [u[k] for k in ["institution","program","semester","subject","code","unit","questions","marked","marks"]] for u in result["units"]))
    keys=["subject","year","unit","number","page","marks","text","path"]
    sheet(wb,"Question index",[k.title() for k in keys],([q[k] for k in keys] for q in result["questions"]),[28,12,20,12,12,12,80,80])
    wb.save(path)

def merge_pdfs(paths,target):
    """Merge in supplied order with bookmarks. Never write onto a source or an existing path."""
    paths=[Path(p).resolve() for p in paths]; target=Path(target).resolve()
    if target in paths or target.exists(): raise ValueError("Choose a new output PDF; existing files and originals are protected.")
    target.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(dir=target.parent,prefix=".pyq_merge_") as tmp:
        draft=Path(tmp)/"merged.pdf"
        with fitz.open() as out:
            toc=[]
            for p in paths:
                with fitz.open(str(p)) as src:
                    if src.needs_pass: raise ValueError(f"Encrypted PDF: {p}")
                    if len(src)==0: continue
                    toc.append([1,p.stem,len(out)+1]); out.insert_pdf(src)
            if not len(out): raise ValueError("No pages to merge.")
            out.set_toc(toc)
            out.save(str(draft),garbage=3,deflate=True)
        # Exclusive create ensures a concurrently created file cannot be overwritten.
        created=False
        try:
            with target.open("xb") as dest, draft.open("rb") as src:
                import shutil
                created=True
                shutil.copyfileobj(src,dest)
                dest.flush(); os.fsync(dest.fileno())
        except Exception:
            if created:
                try: target.unlink()
                except OSError: pass
            raise
