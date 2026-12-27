"""Tk desktop workspace. All scanning and file operations are local."""
from __future__ import annotations
import json
import os
import queue
import subprocess
import sys
import threading
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
from pathlib import Path
from .engine import (FIELDS, UNKNOWN, extract_pdf, parse_syllabus, tesseract_path, build_analysis,
                     QUESTION_PAPER, ANSWER_KEY, DOCUMENT_TYPES)
from .store import Catalog
from .exports import inventory, analysis_workbook, merge_pdfs
from .progress import TaskProgress
from . import __version__

BG="#f2f5f9"; WHITE="#ffffff"; INK="#18253b"; MUTED="#65748a"; NAV="#111c2e"; ACCENT="#078478"
LINE="#dce4ed"; NAV_ACTIVE="#203b50"; NAV_TEXT="#bac8d9"; NAV_DIM="#879ab1"

def open_path(path):
    p=Path(path)
    if not p.exists(): raise FileNotFoundError(path)
    if sys.platform.startswith("win"): os.startfile(str(p))
    elif sys.platform=="darwin": subprocess.Popen(["open",str(p)])
    else: subprocess.Popen(["xdg-open",str(p)])

def table(parent, specs, height=12, selectmode="extended"):
    frame=ttk.Frame(parent,style="White.TFrame")
    tree=ttk.Treeview(frame,columns=[x[0] for x in specs],show="headings",height=height,selectmode=selectmode)
    scroll=ttk.Scrollbar(frame,orient="vertical",command=tree.yview)
    horizontal=ttk.Scrollbar(frame,orient="horizontal",command=tree.xview)
    tree.configure(yscrollcommand=scroll.set,xscrollcommand=horizontal.set)
    tree.grid(row=0,column=0,sticky="nsew"); scroll.grid(row=0,column=1,sticky="ns"); horizontal.grid(row=1,column=0,sticky="ew")
    frame.grid_columnconfigure(0,weight=1); frame.grid_rowconfigure(0,weight=1)
    for name,label,width in specs:
        tree.heading(name,text=label,command=lambda n=name: sort_column(tree,n,False))
        tree.column(name,width=width,minwidth=45,stretch=False)
    for tag,color in [("review","#fff3e2"),("duplicate","#eaf1ff"),("error","#fcebec"),("moved","#e4f5ef"),("missing","#edf0f4")]:
        tree.tag_configure(tag,background=color)
    return frame,tree

def sort_column(tree,col,rev):
    def value(i):
        s=tree.set(i,col)
        try: return (0,float(s.rstrip("%")))
        except ValueError: return (1,s.casefold())
    for idx,i in enumerate(sorted(tree.get_children(""),key=value,reverse=rev)): tree.move(i,"",idx)
    tree.heading(col,command=lambda:sort_column(tree,col,not rev))

def text_box(parent,height=7):
    frm=ttk.Frame(parent,style="White.TFrame")
    t=tk.Text(frm,height=height,wrap="word",font=("Segoe UI",10),bg=WHITE,fg=INK,relief="flat",padx=10,pady=8)
    s=ttk.Scrollbar(frm,command=t.yview); t.configure(yscrollcommand=s.set)
    t.pack(side="left",fill="both",expand=True); s.pack(side="right",fill="y")
    return frm,t

def put_text(widget,value):
    widget.config(state="normal"); widget.delete("1.0","end"); widget.insert("1.0",value); widget.config(state="disabled")

class VaultApp:
    def __init__(self,root,db=None):
        self.root=root; self.catalog=Catalog(db)
        self.root.title("PYQ Vault — Question paper workspace")
        self.root.geometry(f"{min(1320,root.winfo_screenwidth()-40)}x{min(850,root.winfo_screenheight()-85)}"); self.root.minsize(1080,680)
        self.root.configure(bg=BG); self.root.protocol("WM_DELETE_WINDOW",self.close)
        self.busy=False; self.cancel_event=threading.Event(); self.events=queue.Queue()
        self.roots=[]; self.rows={}; self.analysis=None; self.current=""; self.task_done=None
        self.style()
        self.destination=tk.StringVar(value=self.catalog.setting("destination"))
        self.ocr=tk.BooleanVar(value=self.catalog.setting("ocr","1")=="1")
        self.language=tk.StringVar(value=self.catalog.setting("language","eng"))
        self.tesseract=tk.StringVar(value=self.catalog.setting("tesseract",tesseract_path()))
        self.status=tk.StringVar(value="Ready to scan")
        self.progress_counts=tk.StringVar(value="")
        self.progress_time=tk.StringVar(value="")
        self.task_progress=None; self.progress_mode="determinate"
        self.build()
        self.root.after(100,self.poll)
        self.show("scan")

    def style(self):
        s=ttk.Style(self.root); s.theme_use("clam")
        s.configure(".",font=("Segoe UI",10),background=BG,foreground=INK)
        s.configure("TFrame",background=BG); s.configure("White.TFrame",background=WHITE)
        s.configure("Card.TFrame",background=WHITE,bordercolor=LINE,borderwidth=1,relief="solid")
        s.configure("TLabel",background=BG,foreground=INK)
        s.configure("White.TLabel",background=WHITE,foreground=INK)
        s.configure("Muted.TLabel",foreground=MUTED)
        s.configure("Title.TLabel",font=("Segoe UI",24,"bold"),foreground=INK)
        s.configure("Lead.TLabel",font=("Segoe UI",10),foreground=MUTED)
        s.configure("Section.TLabel",font=("Segoe UI",12,"bold"))
        s.configure("CardTitle.TLabel",background=WHITE,foreground=INK,font=("Segoe UI",12,"bold"))
        s.configure("CardMuted.TLabel",background=WHITE,foreground=MUTED,font=("Segoe UI",9))
        for name,color in [("Indexed",INK),("Ready",ACCENT),("Review","#a45b08"),("Other",MUTED),("Duplicate","#3769aa"),("Organized","#087469")]:
            s.configure(name+".Stat.TLabel",font=("Segoe UI",26,"bold"),background=WHITE,foreground=color)
        s.configure("TButton",padding=(11,7),background="#e8edf4",foreground=INK,borderwidth=0,
                    focusthickness=1,focuscolor="#9fb4c9",relief="flat")
        s.map("TButton",background=[("disabled","#e9edf2"),("pressed","#c9d5e2"),("active","#dce6f0")],
              foreground=[("disabled","#97a3b3")])
        s.configure("Accent.TButton",background=ACCENT,foreground=WHITE,font=("Segoe UI",10,"bold"),padding=(15,8))
        s.map("Accent.TButton",background=[("disabled","#9dbdb9"),("pressed","#075d55"),("active","#076d63")],foreground=[("disabled","#eef8f6")])
        s.configure("Treeview",rowheight=32,background=WHITE,fieldbackground=WHITE,foreground=INK,borderwidth=0)
        s.configure("Treeview.Heading",background="#e6edf5",foreground="#34445d",font=("Segoe UI",9,"bold"),padding=8,relief="flat")
        s.map("Treeview",background=[("selected","#146d68")],foreground=[("selected",WHITE)])
        s.configure("TNotebook",background=BG,borderwidth=0); s.configure("TNotebook.Tab",padding=(12,8))
        s.map("TNotebook.Tab",background=[("selected",WHITE),("active","#e2e9f1")])
        s.configure("TEntry",padding=6,fieldbackground=WHITE,bordercolor=LINE,lightcolor=WHITE,darkcolor=WHITE)
        s.configure("TCombobox",padding=5,fieldbackground=WHITE,bordercolor=LINE,arrowcolor=MUTED)
        s.configure("Vault.Horizontal.TProgressbar",background=ACCENT,troughcolor="#dce6ed",bordercolor="#dce6ed",
                    lightcolor=ACCENT,darkcolor=ACCENT,thickness=12,borderwidth=0)

    def button(self,par,text,fn,accent=False,**pack):
        b=ttk.Button(par,text=text,command=fn,style="Accent.TButton" if accent else "TButton")
        b.pack(**pack); return b

    def build(self):
        outer=ttk.Frame(self.root); outer.pack(fill="both",expand=True)
        sidebar=tk.Frame(outer,bg=NAV,width=220); sidebar.pack(side="left",fill="y"); sidebar.pack_propagate(False)
        brand=tk.Frame(sidebar,bg=NAV); brand.pack(fill="x",padx=15,pady=(26,27))
        logo=tk.Canvas(brand,width=40,height=40,bg=NAV,highlightthickness=0); logo.pack(side="left")
        logo.create_rectangle(2,2,38,38,fill=ACCENT,outline="")
        logo.create_rectangle(12,9,28,31,fill="#e7fcf8",outline="")
        logo.create_line(16,15,24,15,fill=ACCENT,width=2)
        logo.create_line(16,20,24,20,fill=ACCENT,width=2)
        logo.create_line(16,25,21,25,fill=ACCENT,width=2)
        brand_text=tk.Frame(brand,bg=NAV); brand_text.pack(side="left",padx=9)
        tk.Label(brand_text,text="PYQ Vault",bg=NAV,fg=WHITE,font=("Segoe UI",16,"bold"),anchor="w").pack(anchor="w")
        tk.Label(brand_text,text=f"Study library  ·  v{__version__}",bg=NAV,fg=NAV_DIM,font=("Segoe UI",8),anchor="w").pack(anchor="w")
        self.nav={}; self.nav_marks={}
        for k,t in [("scan","Scan folders"),("papers","Paper library"),("profiles","Syllabus profiles"),("analysis","PYQ analysis"),("history","Move history")]:
            nav_row=tk.Frame(sidebar,bg=NAV); nav_row.pack(fill="x",padx=8,pady=3)
            mark=tk.Frame(nav_row,bg=NAV,width=3); mark.pack(side="left",fill="y"); self.nav_marks[k]=mark
            b=tk.Button(nav_row,text=t,anchor="w",font=("Segoe UI",11),bg=NAV,fg=NAV_TEXT,activebackground=NAV_ACTIVE,activeforeground=WHITE,relief="flat",bd=0,padx=14,pady=12,cursor="hand2",command=lambda x=k:self.show(x))
            b.pack(side="left",fill="x",expand=True); self.nav[k]=b
        tk.Label(sidebar,text="●  Local & offline",bg=NAV,fg="#86d8c5",font=("Segoe UI",10,"bold"),anchor="w").pack(side="bottom",fill="x",padx=18,pady=(0,22))
        main=ttk.Frame(outer); main.pack(side="left",fill="both",expand=True)
        # Reserve a dedicated grid row for progress before laying out the content.
        # It cannot be squeezed off-screen by a large scan/library panel.
        main.grid_columnconfigure(0,weight=1); main.grid_rowconfigure(0,weight=1)
        self.content=ttk.Frame(main,padding=(22,15)); self.content.grid(row=0,column=0,sticky="nsew")
        self.progress_panel=tk.Frame(main,bg=WHITE,highlightbackground=LINE,highlightthickness=1)
        self.progress_panel.grid(row=1,column=0,sticky="ew",padx=22,pady=(0,12))
        bottom=self.progress_panel; bottom.grid_columnconfigure(0,weight=1)
        tk.Label(bottom,textvariable=self.status,bg=WHITE,fg=INK,font=("Segoe UI",10,"bold"),anchor="w",width=1).grid(row=0,column=0,sticky="ew",padx=(12,8),pady=(9,3))
        tk.Label(bottom,textvariable=self.progress_counts,bg=WHITE,fg=ACCENT,font=("Segoe UI",9,"bold"),anchor="e").grid(row=0,column=1,sticky="e",padx=(0,12),pady=(9,3))
        self.progress=ttk.Progressbar(bottom,style="Vault.Horizontal.TProgressbar",mode="determinate",maximum=100)
        self.progress.grid(row=1,column=0,columnspan=2,sticky="ew",padx=12,pady=(3,3))
        self.cancel_button=ttk.Button(bottom,text="Cancel scan",command=self.cancel_scan,state="disabled")
        self.cancel_button.grid(row=2,column=1,sticky="e",padx=(0,12),pady=(0,8))
        tk.Label(bottom,textvariable=self.progress_time,bg=WHITE,fg=MUTED,font=("Segoe UI",9),anchor="w").grid(row=2,column=0,sticky="ew",padx=12,pady=(0,8))
        self.views={}
        for k,title,subtitle in [
            ("scan","Scan folders","Find PDFs in multiple folders and review every proposed move."),
            ("papers","Paper library","Search across PDF contents, verify metadata and organize selected papers."),
            ("profiles","Syllabus profiles","Teach Vault your university and subject aliases; map questions to unit topics."),
            ("analysis","PYQ analysis","Discover repeated questions and explicit marks by subject and syllabus unit."),
            ("history","Move history","Review every move and safely undo completed batches.")
        ]:
            f=ttk.Frame(self.content)
            ttk.Label(f,text=title,style="Title.TLabel").pack(anchor="w")
            ttk.Label(f,text=subtitle,style="Lead.TLabel").pack(anchor="w",pady=(1,12))
            self.views[k]=f
        self.build_scan(); self.build_papers(); self.build_profiles(); self.build_analysis(); self.build_history()

    def show(self,key,refresh_pairs=True):
        if self.current:
            self.views[self.current].pack_forget(); self.nav[self.current].config(bg=NAV,fg=NAV_TEXT); self.nav_marks[self.current].config(bg=NAV)
        self.current=key; self.nav[key].configure(bg=NAV_ACTIVE,fg=WHITE); self.nav_marks[key].configure(bg=ACCENT)
        self.views[key].pack(fill="both",expand=True)
        if key=="papers": self.refresh_papers(refresh_pairs=refresh_pairs)
        elif key=="profiles": self.refresh_profiles()
        elif key=="history": self.refresh_history()
        elif key=="scan": self.refresh_stats()

    def guard(self):
        if self.busy:
            messagebox.showinfo("Vault is working","Wait for the current operation to finish.",parent=self.root)
            return False
        return True

    def error(self,e): messagebox.showerror("PYQ Vault",str(e),parent=self.root)
    def task(self,title,work,done,cancellable=False,scan=False):
        if not self.guard(): return
        self.busy=True; self.cancel_event.clear(); self.task_done=done
        self.cancel_button.configure(state="normal" if cancellable else "disabled")
        self.task_progress=TaskProgress.begin(title,scan=scan)
        self.scan_button.configure(state="disabled")
        self.render_progress()
        def report(i,n,s):
            from time import monotonic
            self.events.put(("progress",(i,n,s,monotonic())))
        def run():
            try: self.events.put(("done",work(report)))
            except Exception as e: self.events.put(("error",str(e)))
        threading.Thread(target=run,daemon=True).start()
    def cancel_scan(self):
        if not self.busy or not self.task_progress: return
        self.cancel_event.set(); self.task_progress.cancel()
        self.cancel_button.configure(state="disabled")
        self.render_progress()
    def render_progress(self):
        state=self.task_progress
        if state is None: return
        mode="indeterminate" if state.active and state.indeterminate else "determinate"
        if mode!=self.progress_mode:
            self.progress.stop(); self.progress.configure(mode=mode,value=0,maximum=100)
            self.progress_mode=mode
            if mode=="indeterminate": self.progress.start(15)
        if mode=="determinate": self.progress.configure(value=state.percent if state.total is not None else (100 if state.outcome=="Complete" else 0))
        self.status.set(state.status if len(state.status)<=72 else state.status[:44]+"…"+state.status[-25:])
        self.progress_counts.set(state.counts)
        self.progress_time.set(state.timing())
    def poll(self):
        try:
            while True:
                kind,payload=self.events.get_nowait()
                if kind=="progress":
                    self.task_progress.update(*payload)
                else:
                    self.task_progress.finish(payload,error=kind=="error")
                    self.busy=False; self.cancel_button.configure(state="disabled"); self.scan_button.configure(state="normal")
                    self.render_progress()
                    if kind=="error": self.error(payload)
                    else:
                        try: self.task_done(payload)
                        except Exception as e: self.error(e)
        except queue.Empty: pass
        if self.busy: self.render_progress()
        self.root.after(100,self.poll)
    def close(self):
        if self.busy:
            messagebox.showinfo("Operation in progress","Allow it to finish before closing. Scans can be cancelled.",parent=self.root); return
        self.root.destroy()

    # Scan workspace
    def build_scan(self):
        f=self.views["scan"]
        actions=ttk.Frame(f); actions.pack(side="bottom",fill="x",pady=(4,0))
        self.issue_label=tk.StringVar()
        self.scan_button=self.button(actions,"Scan PDFs",self.scan,True,side="left")
        self.button(actions,"Open catalog",lambda:self.show("papers"),side="left",padx=8)
        ttk.Label(actions,textvariable=self.issue_label,style="Muted.TLabel").pack(side="left",padx=4)
        self.button(actions,"Open data folder",lambda:self.safe_open(self.catalog.db.parent),side="right")
        stats=ttk.Frame(f); stats.pack(fill="x",pady=(0,12))
        self.stats={}
        for col,(label,style) in enumerate((("Indexed","Indexed"),("Ready","Ready"),("Needs review","Review"),("Other PDFs","Other"),("Duplicates","Duplicate"),("Organized","Organized"))):
            stats.columnconfigure(col,weight=1,uniform="stats")
            card=ttk.Frame(stats,style="Card.TFrame",padding=(12,8)); card.grid(row=0,column=col,sticky="nsew",padx=(0,6) if col<5 else 0)
            v=tk.StringVar(value="0"); self.stats[label]=v
            ttk.Label(card,text=label,style="CardMuted.TLabel").pack(anchor="w")
            ttk.Label(card,textvariable=v,style=style+".Stat.TLabel").pack(anchor="w",pady=(1,0))
        # Allocate the fixed settings panels from the bottom before the expandable source list.
        panel=ttk.Frame(f,style="Card.TFrame",padding=(12,9)); panel.pack(side="bottom",fill="x",pady=(0,10))
        r=ttk.Frame(panel,style="White.TFrame"); r.pack(fill="x")
        ttk.Label(r,text="OCR settings",style="CardTitle.TLabel").pack(side="left",padx=(0,12))
        ttk.Checkbutton(r,text="Read image-only pages",variable=self.ocr).pack(side="left")
        ttk.Label(r,text="OCR language:",style="White.TLabel").pack(side="left",padx=(20,5))
        ttk.Entry(r,textvariable=self.language,width=13).pack(side="left")
        r=ttk.Frame(panel,style="White.TFrame"); r.pack(fill="x",pady=(8,0))
        ttk.Label(r,text="Tesseract executable:",style="White.TLabel").pack(side="left",padx=(0,6))
        ttk.Entry(r,textvariable=self.tesseract).pack(side="left",fill="x",expand=True)
        self.button(r,"Locate",self.choose_tesseract,side="right",padx=(6,0))
        ttk.Label(panel,text="Tesseract runs only on pages with insufficient extractable text.",style="CardMuted.TLabel").pack(anchor="w",pady=(5,0))
        dst=ttk.Frame(f,style="Card.TFrame",padding=(12,9)); dst.pack(side="bottom",fill="x",pady=(0,10))
        ttk.Label(dst,text="Destination library",style="CardTitle.TLabel").pack(anchor="w",pady=(0,6))
        line=ttk.Frame(dst,style="White.TFrame"); line.pack(fill="x")
        ttk.Entry(line,textvariable=self.destination).pack(side="left",fill="x",expand=True,padx=(0,8))
        self.button(line,"Browse",self.choose_dest,side="right")
        ttk.Label(dst,text="Institution  /  Program  /  Semester  /  Subject  /  Exam PDF + answer key",style="CardMuted.TLabel").pack(anchor="w",pady=(5,0))
        src=ttk.Frame(f,style="Card.TFrame",padding=(12,9)); src.pack(fill="both",expand=True,pady=(0,10))
        r=ttk.Frame(src,style="White.TFrame"); r.pack(fill="x")
        ttk.Label(r,text="Input folders",style="CardTitle.TLabel").pack(side="left")
        self.button(r,"Add folder",self.add_root,True,side="right",padx=(6,0))
        self.button(r,"Remove",self.remove_root,side="right")
        frm,self.rootlist=table(src,[("folder","Folder · includes subfolders",580)],height=3)
        self.rootlist.column("folder",stretch=True)
        frm.pack(fill="both",expand=True,pady=(7,1))
    def refresh_stats(self):
        papers=self.catalog.all()
        by_id={p["id"]:p for p in papers}
        states=[self.catalog.status(p,by_id) for p in papers]
        vals=[len(papers),states.count("Ready"),states.count("Review"),states.count("Other PDFs"),
              sum(bool(p["duplicate"]) for p in papers),states.count("Organized")]
        issues=states.count("Missing")+states.count("Read error")
        self.issue_label.set(f"{issues} missing or unreadable" if issues else "")
        for v,n in zip(self.stats.values(),vals): v.set(str(n))
    def add_root(self):
        if not self.guard(): return
        p=filedialog.askdirectory(parent=self.root,title="Select input folder")
        if p and p not in self.roots:
            self.roots.append(p); self.rootlist.insert("","end",values=(p,))
    def remove_root(self):
        for i in self.rootlist.selection():
            p=self.rootlist.item(i,"values")[0]
            self.roots.remove(p); self.rootlist.delete(i)
    def choose_dest(self):
        p=filedialog.askdirectory(parent=self.root,title="Choose destination library")
        if p: self.destination.set(p); self.catalog.set_setting("destination",p)
    def choose_tesseract(self):
        p=filedialog.askopenfilename(parent=self.root,title="Choose Tesseract executable")
        if p: self.tesseract.set(p)
    def scan(self):
        if not self.guard(): return
        if not self.roots: return self.error("Add at least one input folder.")
        roots=self.roots[:]; dest=self.destination.get().strip()
        if dest and any(Path(x).resolve().is_relative_to(Path(dest).resolve()) for x in roots):
            return self.error("Choose a destination separate from input folders. It may be a subfolder of an input (it will be excluded), but inputs cannot be within it.")
        ocr,lang,exe=self.ocr.get(),self.language.get().strip() or "eng",self.tesseract.get().strip()
        if ocr and not (exe or tesseract_path()):
            if not messagebox.askyesno("OCR unavailable","Tesseract was not found. Scan digital PDFs without OCR?",parent=self.root): return
            ocr=False
        for k,v in [("destination",dest),("ocr",int(self.ocr.get())),("language",lang),("tesseract",exe)]: self.catalog.set_setting(k,v)
        def done(r):
            self.refresh_stats()
            self.show("scan" if r.get("cancelled") else "papers",refresh_pairs=False)
            msg=f'Scanned {r["scanned"]} of {r["found"]} PDFs. {r["errors"]} read errors.\nNo PDF files were moved.'
            if r.get("cancelled"): msg+="\nScan cancelled. Completed records were kept."
            if r["warnings"]: msg+="\n\nFolder warnings:\n"+"\n".join(r["warnings"][:12])
            messagebox.showinfo("Scan cancelled" if r.get("cancelled") else "Scan complete",msg,parent=self.root)
        self.task("Finding PDFs…",lambda report:self.catalog.scan(roots,dest or None,ocr,lang,exe or None,report,self.cancel_event.is_set),done,True,scan=True)

    # Catalog workspace
    def build_papers(self):
        f=self.views["papers"]
        self.search=tk.StringVar(); self.status_filter=tk.StringVar(value="All"); self.type_filter=tk.StringVar(value="All types")
        self.subject_filter=tk.StringVar(value="All subjects"); self.sem_filter=tk.StringVar(value="All semesters")
        line=ttk.Frame(f); line.pack(fill="x",pady=(0,8))
        ttk.Label(line,text="Search").pack(side="left",padx=(0,6))
        ttk.Entry(line,textvariable=self.search).pack(side="left",fill="x",expand=True,padx=(0,8))
        self.subject_combo=ttk.Combobox(line,textvariable=self.subject_filter,state="readonly",width=22)
        self.subject_combo.pack(side="left",padx=3)
        self.sem_combo=ttk.Combobox(line,textvariable=self.sem_filter,state="readonly",width=14); self.sem_combo.pack(side="left",padx=3)
        ttk.Combobox(line,textvariable=self.status_filter,state="readonly",width=18,values=["All","Ready","Review","Duplicates","Organized","Other PDFs","Read error","Missing","No answer key","Unpaired keys","Needs OCR","Unclear type","Conflicting years","Missing year","Missing subject","Unclear subject","Conflicting course code","Limited evidence","Unpaired key","Check linked paper"]).pack(side="left")
        for var in (self.search,self.subject_filter,self.sem_filter,self.status_filter,self.type_filter):
            var.trace_add("write",lambda *x:self.render_papers() if self.current=="papers" else None)
        r=ttk.Frame(f); r.pack(fill="x",pady=(0,8))
        self.button(r,"Edit / verify",self.edit_selected,side="left")
        self.button(r,"Open PDF",self.open_selected,side="left",padx=5)
        self.button(r,"Select ready",self.select_ready,side="left")
        self.button(r,"Move selected",self.move_selected,True,side="left",padx=6)
        self.button(r,"Export inventory",self.export_inventory,side="right")
        self.button(r,"Merge PDFs",self.merge_selected,side="right",padx=5)
        r=ttk.Frame(f); r.pack(fill="x",pady=(0,8))
        self.button(r,"Open answer key",self.open_answer_key,side="left")
        self.button(r,"Pair answer key",self.pair_selected,side="left",padx=5)
        self.button(r,"Open linked paper",self.open_linked_paper,side="left")
        ttk.Combobox(r,textvariable=self.type_filter,state="readonly",width=19,values=["All types",*DOCUMENT_TYPES]).pack(side="right")
        self.button(r,"Review groups",self.review_groups,side="left",padx=5)
        specs=[("id","ID",50),("status","Status",105),("reason","Review reason",150),("kind","Type",104),("pair","Answer key / pair",130),("subject","Subject",183),("code","Code",77),("semester","Sem",60),("year","Year",69),("exam","Exam",110),("set","Set",65),("confidence","Score",65),("duplicate","Duplicates",135),("file","File",270),("institution","Institution",180),("program","Program",150)]
        frm,self.papertree=table(f,specs,height=5); frm.pack(fill="both",expand=True)
        self.papertree.bind("<<TreeviewSelect>>",lambda e:self.selected_details())
        self.papertree.bind("<Double-1>",lambda e:self.edit_selected())
        self.paper_count=tk.StringVar(); ttk.Label(f,textvariable=self.paper_count,style="Muted.TLabel").pack(anchor="w",pady=(5,6))
        bottom=ttk.Frame(f,style="White.TFrame",padding=8); bottom.pack(fill="both")
        ttk.Label(bottom,text="Selected paper details and extracted text",style="White.TLabel",font=("Segoe UI",11,"bold")).pack(anchor="w",padx=7)
        preview,self.details=text_box(bottom,height=4); preview.pack(fill="both",expand=True); self.details.config(state="disabled")
        r=ttk.Frame(f); r.pack(side="bottom",before=frm,fill="x",pady=(8,0))
        self.button(r,"Bulk edit",self.bulk_edit,side="left")
        self.button(r,"Reclassify unverified",self.reclassify,side="left",padx=6)
        self.button(r,"Remove missing records",self.remove_missing,side="left",padx=6)
        self.button(r,"Analyze selected / visible",self.analyze_from_papers,side="right")
    def paper_status(self,p):
        return self.catalog.status(p,self.rows)

    def review_group(self,p):
        if self.paper_status(p)!="Review": return ""
        return self.catalog.review_reason(p) or "Check linked paper"

    def review_groups(self):
        from collections import Counter
        counts=Counter(filter(None,(self.review_group(p) for p in self.rows.values())))
        if not counts: return messagebox.showinfo("Review","No PDFs need review.",parent=self.root)
        dlg=tk.Toplevel(self.root)
        dlg.title("Review by reason")
        dlg.transient(self.root)
        box=ttk.Frame(dlg,padding=18); box.pack(fill="both",expand=True)
        ttk.Label(box,text="Review by reason",style="Section.TLabel").pack(anchor="w")
        ttk.Label(box,text="Choose a group to filter the library. Select related rows to bulk edit.",style="Muted.TLabel").pack(pady=9)
        def choose(reason):
            dlg.destroy()
            self.search.set(""); self.sem_filter.set("All semesters")
            self.subject_filter.set("All subjects"); self.type_filter.set("All types")
            self.status_filter.set(reason)
            self.papertree.selection_set([])
        for reason,count in counts.most_common():
            self.button(box,f"{reason}   ·   {count}",lambda r=reason:choose(r),fill="x",pady=2)

    def refresh_papers(self,refresh_pairs=True):
        if refresh_pairs and not self.busy: self.catalog.refresh_pairs()
        self.rows={p["id"]:p for p in self.catalog.all()}
        self.keys_by_paper={}
        for p in self.rows.values():
            if p["document_type"]==ANSWER_KEY and p["paired_paper_id"] is not None and self.catalog.ready(p) and self.catalog.readable(p):
                self.keys_by_paper.setdefault(p["paired_paper_id"],[]).append(p)
        self.subject_combo.configure(values=["All subjects"]+sorted({p["subject"] for p in self.rows.values()}))
        self.sem_combo.configure(values=["All semesters"]+sorted({p["semester"] for p in self.rows.values()},key=lambda x:(not x.isdigit(),int(x) if x.isdigit() else x)))
        self.render_papers()
    def render_papers(self):
        if not hasattr(self,"papertree"): return
        selection=set(self.papertree.selection())
        self.papertree.delete(*self.papertree.get_children())
        query=self.search.get().casefold().strip(); sub=self.subject_filter.get(); sem=self.sem_filter.get(); status=self.status_filter.get(); kind=self.type_filter.get()
        # Default catalog order keeps linked keys directly below their question paper.
        attached={k["id"] for q in self.keys_by_paper.values() for k in q}
        ordered=[]
        for id,p in self.rows.items():
            if id in attached: continue
            ordered.append(p); ordered.extend(self.keys_by_paper.get(id,[]))
        for p in ordered:
            id=p["id"]
            q=self.rows.get(p["paired_paper_id"]) if p["document_type"]==ANSWER_KEY else None
            if sub!="All subjects" and p["subject"]!=sub and (not q or q["subject"]!=sub): continue
            if sem!="All semesters" and p["semester"]!=sem and (not q or q["semester"]!=sem): continue
            if kind!="All types" and p["document_type"]!=kind: continue
            s=self.paper_status(p)
            if status=="Duplicates" and not p["duplicate"]: continue
            if status=="No answer key" and (p["document_type"]!=QUESTION_PAPER or self.keys_by_paper.get(id)): continue
            if status=="Unpaired keys" and (p["document_type"]!=ANSWER_KEY or self.catalog.ready(p)): continue
            if status not in ("All","Duplicates","No answer key","Unpaired keys") and s!=status and self.review_group(p)!=status: continue
            if query:
                haystack=" ".join(str(v) for v in p.values()).casefold()
                if not all(term in haystack for term in query.split()): continue
            tag={"Missing":"missing","Read error":"error","Organized":"moved","Review":"review"}.get(s,"duplicate" if p["duplicate"] else "")
            pair="—"
            if p["document_type"]==QUESTION_PAPER:
                n=len(self.keys_by_paper.get(id,[])); pair=f"{n} linked" if n else "No key found"
            elif p["document_type"]==ANSWER_KEY:
                pair=f'Paper #{p["paired_paper_id"]}' if self.catalog.ready(p) else "Review pairing"
                if q and q["moved"] and p["moved"] and Path(q["path"]).parent!=Path(p["path"]).parent: pair+=" (elsewhere)"
            self.papertree.insert("","end",iid=str(id),values=(id,s,self.review_group(p) or "—",p["document_type"],pair,p["subject"],p["code"],p["semester"],p["year"],p["exam"],p["paper_set"],p["confidence"],p["duplicate"] or "—",Path(p["path"]).name,p["institution"],p["program"]),tags=(tag,))
        self.papertree.selection_set([i for i in selection if self.papertree.exists(i)])
        self.paper_count.set(f'{len(self.papertree.get_children())} visible  •  {len(self.rows)} total  •  Ctrl/Shift-click to select multiple PDFs')
        self.selected_details()
    def selected_ids(self):
        chosen=set(self.papertree.selection())
        return [int(i) for i in self.papertree.get_children() if i in chosen]
    def selected_details(self):
        ids=self.selected_ids()
        if not ids: return put_text(self.details,"Choose a paper to inspect extracted text and metadata.")
        p=self.rows[ids[0]]
        data=f'#{p["id"]}  |  {p["path"]}\n'+"  •  ".join(f"{k.replace('_',' ').title()}: {p[k]}" for k in FIELDS)
        data+=f'\n{p["pages"]} pages  •  OCR: {"yes" if p["ocr"] else "no"}  •  verified: {"yes" if p["confirmed"] else "no"}'
        data+=f'\nType: {p["document_type"]}'
        if p["document_type"]==QUESTION_PAPER:
            keys=self.keys_by_paper.get(p["id"],[])
            data+="\nAnswer keys: "+(", ".join(f'#{k["id"]} {Path(k["path"]).name}' for k in keys) or "No linked answer key")
        elif p["document_type"]==ANSWER_KEY:
            data+="\nPairing: "+p["pair_note"]
            if p["paired_paper_id"] in self.rows:
                q=self.rows[p["paired_paper_id"]]
                data+=f'\nLinked paper: #{p["paired_paper_id"]} {q["path"]}'
                if p["moved"] and q["moved"] and Path(p["path"]).parent!=Path(q["path"]).parent:
                    data+="\nThese PDFs are organized in different folders. Undo the prior key move, then organize it again."
        if p["duplicate"]: data+="\nDuplicate candidates: "+p["duplicate"]
        if p["notes"]: data+="\nReview: "+p["notes"]
        if p["error"]: data+="\nRead error: "+p["error"]
        data+="\n\n"+p["text"][:50000]
        if len(p["text"])>50000: data+="\n[Preview limited; entire extracted text remains searchable.]"
        put_text(self.details,data)
    def safe_open(self,path):
        try: open_path(path)
        except Exception as e: self.error(e)
    def open_selected(self):
        ids=self.selected_ids()
        if ids: self.safe_open(self.rows[ids[0]]["path"])
        else: self.error("Select a PDF.")
    def open_answer_key(self):
        ids=self.selected_ids()
        if len(ids)!=1: return self.error("Select one question paper or answer key.")
        p=self.rows[ids[0]]
        if p["document_type"]==ANSWER_KEY: return self.safe_open(p["path"])
        keys=[k for k in self.catalog.answer_keys(p["id"]) if self.catalog.ready(k)]
        if not keys: return self.error("No linked answer key found. Scan answer keys or pair one manually.")
        if len(keys)==1: return self.safe_open(keys[0]["path"])
        dlg=tk.Toplevel(self.root); dlg.title("Open answer key"); dlg.geometry("760x320"); dlg.transient(self.root); dlg.grab_set()
        box=ttk.Frame(dlg,padding=15); box.pack(fill="both",expand=True)
        ttk.Label(box,text="Choose an answer key",style="Section.TLabel").pack(anchor="w",pady=(0,8))
        frm,tree=table(box,[("id","ID",60),("file","File",440),("pair","Pairing",180)],7,"browse")
        frm.pack(fill="both",expand=True)
        for k in keys: tree.insert("","end",iid=str(k["id"]),values=(k["id"],Path(k["path"]).name,k["pair_mode"]))
        tree.selection_set(str(keys[0]["id"]))
        def open_key():
            if tree.selection():
                k=self.catalog.paper(int(tree.selection()[0])); dlg.destroy(); self.safe_open(k["path"])
        self.button(box,"Open selected key",open_key,True,side="right",pady=8)
        tree.bind("<Double-1>",lambda e:open_key())
    def open_linked_paper(self):
        ids=self.selected_ids()
        if len(ids)!=1 or self.rows[ids[0]]["document_type"]!=ANSWER_KEY:
            return self.error("Select one answer key.")
        p=self.catalog.paper(ids[0]); q=self.catalog.paper(p["paired_paper_id"])
        if not self.catalog.ready(p) or not self.catalog.readable(q): return self.error("No readable question paper is linked.")
        self.safe_open(q["path"])
    def pair_selected(self):
        if not self.guard(): return
        ids=self.selected_ids()
        if len(ids)!=1 or self.rows[ids[0]]["document_type"]!=ANSWER_KEY:
            return self.error("Select one answer-key row. If it is mislabeled, use Edit / verify to change its document type first.")
        p=self.rows[ids[0]]
        questions=[q for q in self.catalog.all() if q["document_type"]==QUESTION_PAPER and self.catalog.readable(q)]
        dlg=tk.Toplevel(self.root); dlg.title(f"Pair answer key #{p['id']}"); dlg.geometry("900x530"); dlg.transient(self.root); dlg.grab_set()
        box=ttk.Frame(dlg,padding=16); box.pack(fill="both",expand=True)
        ttk.Label(box,text=Path(p["path"]).name,style="Section.TLabel",wraplength=850).pack(anchor="w")
        ttk.Label(box,text=p["pair_note"]+"  Choose the matching paper after checking the exam details.",wraplength=850).pack(anchor="w",pady=6)
        if p["moved"]: ttk.Label(box,text="Already organized: changing the pairing does not relocate it; undo its earlier move if needed.",wraplength=850).pack(anchor="w")
        search=tk.StringVar(); ttk.Entry(box,textvariable=search).pack(fill="x",pady=6)
        frm,tree=table(box,[("id","ID",50),("subject","Subject",190),("code","Code",85),("year","Year",60),("session","Session",80),("exam","Exam",80),("set","Set",55),("file","File",260)],11,"browse")
        frm.pack(fill="both",expand=True)
        def populate(*_):
            tree.delete(*tree.get_children())
            for q in questions:
                if not all(t in " ".join(str(q[k]) for k in ("subject","code","year","session","exam","paper_set","path","institution","program")).casefold() for t in search.get().casefold().split()): continue
                tree.insert("","end",iid=str(q["id"]),values=(q["id"],q["subject"],q["code"],q["year"],q["session"],q["exam"],q["paper_set"],Path(q["path"]).name))
            if p["paired_paper_id"] and tree.exists(str(p["paired_paper_id"])): tree.selection_set(str(p["paired_paper_id"]))
        populate(); search.trace_add("write",populate)
        def save(mode):
            qid=None
            if mode=="manual":
                if not tree.selection(): return messagebox.showwarning("Select paper","Select the corresponding question paper.",parent=dlg)
                qid=int(tree.selection()[0]); q=self.catalog.paper(qid)
                if not messagebox.askyesno("Confirm pairing",f'Link this answer key to paper #{qid}?\n\n{q["path"]}\n\nConfirm only if they belong to the same examination and set.',parent=dlg): return
            try: self.catalog.set_pair(p["id"],qid,mode)
            except Exception as exc: return self.error(exc)
            dlg.destroy(); self.refresh_papers()
        buttons=ttk.Frame(box); buttons.pack(fill="x",pady=(10,0))
        self.button(buttons,"Link selected paper",lambda:save("manual"),True,side="right")
        self.button(buttons,"Use auto matching",lambda:save("auto"),side="left")
        self.button(buttons,"Hold unpaired",lambda:save("unpaired"),side="left",padx=6)
        self.button(buttons,"Open paper",lambda:self.safe_open(self.catalog.paper(int(tree.selection()[0]))["path"]) if tree.selection() else None,side="left")
        self.button(buttons,"Open key",lambda:self.safe_open(p["path"]),side="left",padx=5)
        self.button(buttons,"Cancel",dlg.destroy,side="right",padx=6)
    def edit_selected(self):
        if not self.guard(): return
        ids=self.selected_ids()
        if len(ids)!=1: return self.error("Select exactly one PDF to edit.")
        p=self.rows[ids[0]]
        dlg=tk.Toplevel(self.root); dlg.title(f"Verify paper #{p['id']}"); dlg.geometry("700x760"); dlg.transient(self.root); dlg.grab_set()
        box=ttk.Frame(dlg,padding=18); box.pack(fill="both",expand=True)
        ttk.Label(box,text=Path(p["path"]).name,style="Section.TLabel",wraplength=640).pack(anchor="w",pady=(0,10))
        form=ttk.Frame(box); form.pack(fill="x"); form.columnconfigure(1,weight=1); values={}
        for i,k in enumerate(FIELDS):
            ttk.Label(form,text=k.replace("_"," ").title()).grid(row=i,column=0,sticky="w",pady=3,padx=(0,8))
            v=tk.StringVar(value=p[k]); values[k]=v
            ttk.Entry(form,textvariable=v).grid(row=i,column=1,sticky="ew",pady=3)
        ttk.Label(form,text="Document type").grid(row=len(FIELDS),column=0,sticky="w",pady=3)
        values["document_type"]=tk.StringVar(value=p["document_type"])
        ttk.Combobox(form,textvariable=values["document_type"],values=DOCUMENT_TYPES,state="readonly").grid(row=len(FIELDS),column=1,sticky="ew",pady=3)
        ttk.Label(box,text="Review the document before checking verification. Unknown fields are allowed.",wraplength=630).pack(anchor="w",pady=8)
        confirmed=tk.BooleanVar(value=bool(p["confirmed"]))
        ttk.Checkbutton(box,text="I verified this document and approve its metadata",variable=confirmed).pack(anchor="w")
        frm,t=text_box(box,height=10); frm.pack(fill="both",expand=True,pady=7); put_text(t,p["notes"]+"\n"+p["text"][:20000])
        rr=ttk.Frame(box); rr.pack(fill="x")
        def save():
            self.catalog.edit(p["id"],{k:v.get() for k,v in values.items()},confirmed.get())
            dlg.destroy(); self.refresh_papers()
        self.button(rr,"Save metadata",save,True,side="right")
        self.button(rr,"Open PDF",lambda:self.safe_open(p["path"]),side="left")
    def bulk_edit(self):
        if not self.guard(): return
        ids=self.selected_ids()
        if len(ids)<2: return self.error("Select at least two papers for bulk editing.")
        dlg=tk.Toplevel(self.root); dlg.title(f"Bulk edit {len(ids)} papers"); dlg.geometry("660x530"); dlg.transient(self.root); dlg.grab_set()
        box=ttk.Frame(dlg,padding=18); box.pack(fill="both",expand=True)
        ttk.Label(box,text=f"Edit metadata for {len(ids)} selected papers",style="Section.TLabel").pack(anchor="w")
        ttk.Label(box,text="Blank fields keep each paper's existing value. Enter Unknown to clear a field. This does not move files.",wraplength=600).pack(anchor="w",pady=8)
        form=ttk.Frame(box); form.pack(fill="both",expand=True); form.columnconfigure(1,weight=1); values={}
        for i,k in enumerate(FIELDS):
            ttk.Label(form,text=k.replace("_"," ").title()).grid(row=i,column=0,sticky="w",padx=(0,8),pady=2)
            v=tk.StringVar(); values[k]=v
            ttk.Entry(form,textvariable=v).grid(row=i,column=1,sticky="ew",pady=2)
        confirmed=tk.BooleanVar(value=False)
        ttk.Checkbutton(box,text="I verified all selected papers",variable=confirmed).pack(anchor="w",pady=6)
        def save():
            self.catalog.bulk_edit(ids,{k:v.get() for k,v in values.items()},confirmed.get())
            dlg.destroy(); self.refresh_papers()
        self.button(box,"Apply changes",save,True,side="right",pady=8)
    def select_ready(self):
        visible=[(i,self.rows[int(i)]) for i in self.papertree.get_children()]
        ready=[(i,p) for i,p in visible if self.paper_status(p)=="Ready"]
        duplicate_count=sum(bool(p["duplicate"]) for _,p in ready)
        include=False
        if duplicate_count:
            include=messagebox.askyesnocancel(
                "Include duplicate candidates?",
                f"{duplicate_count} ready files are duplicate candidates.\n\n"
                "Yes: select all ready files, preserving every copy.\n"
                "No: select ready files without duplicate candidates.\n"
                "Cancel: leave the current selection unchanged.\n\n"
                "Neither option deletes or overwrites files.",parent=self.root)
            if include is None: return
        ids=[]
        for i,p in ready:
            if p["duplicate"] and not include: continue
            if p["document_type"]==ANSWER_KEY:
                q=self.rows.get(p["paired_paper_id"])
                if not q or (q["duplicate"] and not q["moved"] and not include): continue
                # The plan requires explicitly selected duplicate papers.
                if q["duplicate"] and not q["moved"] and str(q["id"]) not in {j for j,_ in ready}: continue
            ids.append(i)
        self.papertree.selection_set(ids)
    def move_selected(self):
        if not self.guard(): return
        ids=self.selected_ids()
        if not ids: return self.error("Select papers to move. Use Select ready to select ready files, with or without duplicate candidates.")
        if not self.destination.get().strip():
            self.choose_dest()
            if not self.destination.get().strip(): return
        try:
            dest=self.destination.get().strip(); plan=self.catalog.plan(ids,dest); self.catalog.set_setting("destination",dest)
        except Exception as e: return self.error(e)
        if not plan: return self.error("No files need to move.")
        dlg=tk.Toplevel(self.root); dlg.title("Review proposed moves"); dlg.geometry("850x530"); dlg.transient(self.root); dlg.grab_set()
        box=ttk.Frame(dlg,padding=16); box.pack(fill="both",expand=True)
        dups=sum(bool(p["duplicate"]) for p,_ in plan)
        keys=sum(p["document_type"]==ANSWER_KEY for p,_ in plan)
        ttk.Label(box,text=f'Review {len(plan)} moves · {keys} answer keys · {dups} duplicate candidates',style="Section.TLabel").pack(anchor="w")
        ttk.Label(box,text="Matched, nonduplicate keys may be included automatically. Original locations are removed only after verification. Existing files will never be overwritten.",wraplength=790).pack(anchor="w",pady=8)
        frm,t=text_box(box); frm.pack(fill="both",expand=True); put_text(t,"\n\n".join(f'#{p["id"]} [{p["document_type"]}] {p["path"]}\n  → {target}'+(f'\n  Paired with paper #{p["paired_paper_id"]}' if p["document_type"]==ANSWER_KEY else "")+(f'\n  {p["duplicate"]}' if p["duplicate"] else "") for p,target in plan))
        rr=ttk.Frame(box); rr.pack(fill="x",pady=(10,0))
        def yes():
            dlg.destroy()
            self.task("Moving PDFs...",lambda report:self.catalog.move(plan,report),self.move_done)
        self.button(rr,"Cancel",dlg.destroy,side="right",padx=6)
        self.button(rr,"Confirm move",yes,True,side="right")
    def move_done(self,result):
        count,failures=result; self.refresh_papers(); self.refresh_stats(); self.refresh_history()
        msg=f"{count} PDFs moved successfully. Use Move history to undo a completed batch."
        if failures: msg+="\n\nNot completed:\n"+"\n".join(failures[:20])
        messagebox.showinfo("Move result",msg,parent=self.root)
    def export_inventory(self):
        if not self.guard(): return
        papers=[self.rows[int(i)] for i in self.papertree.get_children()]
        if not papers: return self.error("No visible papers to export.")
        path=filedialog.asksaveasfilename(parent=self.root,defaultextension=".xlsx",filetypes=[("Excel workbook","*.xlsx")],initialfile="PYQ_Inventory.xlsx")
        if path: self.task("Exporting inventory...",lambda report:inventory(path,papers),lambda _:messagebox.showinfo("Exported",path,parent=self.root))
    def merge_selected(self):
        if not self.guard(): return
        ids=self.selected_ids()
        if len(ids)<2: return self.error("Select two or more PDFs to merge. They are merged in the displayed table order.")
        paths=[self.rows[i]["path"] for i in ids]
        path=filedialog.asksaveasfilename(parent=self.root,defaultextension=".pdf",filetypes=[("PDF","*.pdf")],initialfile="Merged_PYQs.pdf")
        if path:
            if not messagebox.askyesno("Merge PDFs","Merge in current table order?\n\n"+"\n".join(Path(p).name for p in paths[:12]),parent=self.root): return
            self.task("Merging PDFs...",lambda report:merge_pdfs(paths,path),lambda _:messagebox.showinfo("Merged",path,parent=self.root))
    def reclassify(self):
        if not self.guard(): return
        def done(n):
            self.refresh_papers(refresh_pairs=False)
            self.refresh_stats()
            messagebox.showinfo("Updated",f"{n} unverified records reclassified. {self.stats['Ready'].get()} ready, {self.stats['Needs review'].get()} need review. No files moved.",parent=self.root)
        self.task("Reclassifying cached text…",lambda report:self.catalog.resuggest(progress=report),done)
    def remove_missing(self):
        if not self.guard(): return
        if messagebox.askyesno("Clean catalog","Remove missing-file records without move history? This does not delete PDFs.",parent=self.root):
            n=self.catalog.remove_missing(); self.refresh_papers(); messagebox.showinfo("Catalog cleaned",f"{n} records removed.",parent=self.root)

    # Syllabus profile workspace
    def build_profiles(self):
        f=self.views["profiles"]
        line=ttk.Frame(f); line.pack(fill="x",pady=(0,8))
        self.button(line,"New profile",lambda:self.profile_dialog(),True,side="left")
        self.button(line,"Edit profile",self.edit_profile,side="left",padx=5)
        self.button(line,"Delete profile",self.delete_profile,side="left")
        self.button(line,"Export JSON",self.export_profiles,side="right")
        self.button(line,"Import JSON",self.import_profiles,side="right",padx=5)
        frm,self.profiletree=table(f,[("subject","Subject",240),("code","Code",95),("semester","Semester",90),("institution","Institution",210),("program","Program",150),("aliases","Aliases",160),("units","Units",65)],height=13,selectmode="browse")
        frm.pack(fill="both",expand=True)
        self.profiletree.bind("<Double-1>",lambda e:self.edit_profile())
        self.profiletree.bind("<<TreeviewSelect>>",lambda e:self.profile_details())
        panel=ttk.Frame(f,style="White.TFrame",padding=12); panel.pack(fill="both",pady=10)
        ttk.Label(panel,text="Selected profile and unit topics",style="White.TLabel",font=("Segoe UI",12,"bold")).pack(anchor="w")
        frm,self.profiletext=text_box(panel,10); frm.pack(fill="both",expand=True,pady=(5,0)); self.profiletext.config(state="disabled")
        ttk.Label(f,text="Profiles are optional. Explicit paper headers and filename hints are used first; add aliases for abbreviations, local formats and unit-level analysis.",wraplength=870,style="Muted.TLabel").pack(anchor="w")
    def refresh_profiles(self):
        self.profiles={p["id"]:p for p in self.catalog.profiles()}
        self.profiletree.delete(*self.profiletree.get_children())
        for id,p in self.profiles.items():
            self.profiletree.insert("","end",iid=str(id),values=(p["subject"],p.get("code",""),p.get("semester",""),p.get("institution",""),p.get("program",""),", ".join(p.get("aliases",[])),len(p.get("units",{}))))
        self.profile_details()
    def profile_details(self):
        ids=self.profiletree.selection()
        if not ids: return put_text(self.profiletext,"Select a profile, or create one to improve classification and unit mapping.")
        p=self.profiles[int(ids[0])]
        put_text(self.profiletext,"\n".join(f"{u}: "+ "; ".join(k) for u,k in p.get("units",{}).items()) or "No unit topics yet.")
    def profile_dialog(self,p=None):
        if not self.guard(): return
        p=p or {}
        dlg=tk.Toplevel(self.root); dlg.title("Syllabus profile"); dlg.geometry("720x680"); dlg.transient(self.root); dlg.grab_set()
        box=ttk.Frame(dlg,padding=17); box.pack(fill="both",expand=True)
        ttk.Label(box,text="Subject and syllabus mapping",style="Section.TLabel").pack(anchor="w",pady=(0,6))
        form=ttk.Frame(box); form.pack(fill="x"); form.columnconfigure(1,weight=1); values={}
        for i,k in enumerate(("subject","code","semester","institution","program","aliases")):
            label=k.capitalize() + (" (comma separated)" if k=="aliases" else "")
            ttk.Label(form,text=label).grid(row=i,column=0,sticky="w",padx=(0,8),pady=3)
            v=tk.StringVar(value=", ".join(p.get(k,[])) if k=="aliases" else p.get(k,"")); values[k]=v
            ttk.Entry(form,textvariable=v).grid(row=i,column=1,sticky="ew",pady=3)
        ttk.Label(box,text="Unit topics: one unit per line; separate topics with semicolons.",wraplength=660).pack(anchor="w",pady=(12,3))
        ttk.Label(box,text="Example: Unit 1: transactions; atomicity; consistency; isolation",style="Muted.TLabel",wraplength=660).pack(anchor="w",pady=(0,5))
        frm,t=text_box(box,12); frm.pack(fill="both",expand=True)
        t.insert("1.0","\n".join(f"{u}: "+"; ".join(k) for u,k in p.get("units",{}).items()))
        r=ttk.Frame(box); r.pack(fill="x",pady=10)
        note=tk.StringVar(value="Imported PDF headings are a draft; edit topics before saving.")
        ttk.Label(box,textvariable=note,wraplength=660,style="Muted.TLabel").pack(anchor="w")
        def import_pdf():
            if not self.guard(): return
            path=filedialog.askopenfilename(parent=dlg,filetypes=[("PDF","*.pdf")])
            if not path: return
            if t.get("1.0","end").strip() and not messagebox.askyesno("Replace unit draft","Replace the existing unit-topic text with extracted syllabus units?",parent=dlg): return
            ocr,lang,exe=self.ocr.get(),self.language.get() or "eng",self.tesseract.get() or None
            def done(res):
                if not dlg.winfo_exists(): return
                units,warnings=res
                if not units:
                    messagebox.showwarning("No explicit units found","Add units manually. PDF may use nonstandard headings or scanned images.",parent=dlg); return
                t.delete("1.0","end"); t.insert("1.0","\n".join(f"{u}: "+"; ".join(k) for u,k in units.items()))
                note.set(f"Found {len(units)} unit headings. Review extracted draft. "+" ".join(warnings[:2]))
            def work(report):
                text,_,_,warn=extract_pdf(path,ocr,lang,exe)
                return parse_syllabus(text),warn
            self.task("Reading syllabus PDF...",work,done)
        def save():
            if not self.guard(): return
            try:
                obj={k:v.get().strip() for k,v in values.items() if k!="aliases"}
                obj["aliases"]=[a.strip() for a in values["aliases"].get().split(",") if a.strip()]
                units={}
                for l in t.get("1.0","end").splitlines():
                    if not l.strip(): continue
                    if ":" not in l: raise ValueError("Each unit line needs a colon after its name.")
                    name,topics=l.split(":",1)
                    if not name.strip(): raise ValueError("Enter a unit name before ':'.")
                    units[name.strip()]=[a.strip() for a in topics.split(";") if a.strip()]
                obj["units"]=units
                if p.get("id"): obj["id"]=p["id"]
                self.catalog.save_profile(obj)
                dlg.destroy(); self.refresh_profiles()
            except Exception as e: messagebox.showerror("Profile",str(e),parent=dlg)
        self.button(r,"Import units from PDF",import_pdf,side="left")
        self.button(r,"Save profile",save,True,side="right")
    def edit_profile(self):
        ids=self.profiletree.selection()
        if ids: self.profile_dialog(self.profiles[int(ids[0])])
        else: self.error("Select a profile.")
    def delete_profile(self):
        if not self.guard(): return
        ids=self.profiletree.selection()
        if ids and messagebox.askyesno("Delete profile","Delete this metadata profile? No papers are deleted.",parent=self.root):
            self.catalog.delete_profile(int(ids[0])); self.refresh_profiles()
    def export_profiles(self):
        path=filedialog.asksaveasfilename(parent=self.root,defaultextension=".json",filetypes=[("JSON","*.json")],initialfile="Syllabus_Profiles.json")
        if path:
            try:
                data=[{k:v for k,v in p.items() if k!="id"} for p in self.catalog.profiles()]
                Path(path).write_text(json.dumps(data,indent=2,ensure_ascii=False),encoding="utf-8")
                messagebox.showinfo("Exported",path,parent=self.root)
            except Exception as e: self.error(e)
    def import_profiles(self):
        if not self.guard(): return
        path=filedialog.askopenfilename(parent=self.root,filetypes=[("JSON","*.json")])
        if not path: return
        count=0
        try:
            data=json.loads(Path(path).read_text(encoding="utf-8"))
            if not isinstance(data,list): raise ValueError("Expected a JSON list of profiles.")
            for p in data:
                if not isinstance(p,dict): raise ValueError("Each profile must be a JSON object.")
                p=dict(p); p.pop("id",None); self.catalog.save_profile(p); count+=1
            self.refresh_profiles()
            messagebox.showinfo("Imported",f"Added {count} profiles. Reclassify unverified papers in the library.",parent=self.root)
        except Exception as e:
            self.refresh_profiles()
            self.error(f"Imported {count} profiles before stopping: {e}")

    # Analysis workspace
    def build_analysis(self):
        f=self.views["analysis"]
        toolbar=ttk.Frame(f); toolbar.pack(fill="x",pady=(0,10))
        self.threshold=tk.DoubleVar(value=.72)
        ttk.Label(toolbar,text="Minimum lexical similarity").pack(side="left")
        self.threshold_label=tk.StringVar(value="72%")
        ttk.Scale(toolbar,from_=.50,to=.95,variable=self.threshold,length=130,command=lambda x:self.threshold_label.set(f"{float(x):.0%}")).pack(side="left",padx=8)
        ttk.Label(toolbar,textvariable=self.threshold_label).pack(side="left",padx=(0,8))
        self.button(toolbar,"Analyze all readable PYQs",self.analyze_all,True,side="left")
        self.button(toolbar,"Export analysis",self.export_analysis,side="right")
        self.summary=tk.StringVar(value="No analysis has been run yet.")
        ttk.Label(f,textvariable=self.summary,style="Section.TLabel",wraplength=900).pack(anchor="w",pady=(0,8))
        self.analysis_tabs=ttk.Notebook(f); self.analysis_tabs.pack(fill="both",expand=True)
        repeated=ttk.Frame(self.analysis_tabs,padding=5); units=ttk.Frame(self.analysis_tabs,padding=5); questions=ttk.Frame(self.analysis_tabs,padding=5)
        self.analysis_tabs.add(repeated,text="Repeated questions"); self.analysis_tabs.add(units,text="Unit & marks"); self.analysis_tabs.add(questions,text="Question index")
        frm,self.repeattree=table(repeated,[("count","Distinct papers",115),("subject","Subject",190),("text","Representative question",600)],height=12,selectmode="browse"); frm.pack(fill="both",expand=True)
        frm,self.unittree=table(units,[("subject","Subject",180),("unit","Unit",110),("questions","Questions",95),("marked","Marked",90),("marks","Explicit marks sum",150),("institution","Institution",190),("program","Program",125),("semester","Sem",65),("code","Code",90)],height=12,selectmode="browse"); frm.pack(fill="both",expand=True)
        frm,self.qtree=table(questions,[("subject","Subject",150),("year","Year",60),("unit","Unit",100),("number","Q",50),("page","Page",60),("marks","Marks",60),("text","Question",560),("path","Source PDF",280)],height=12,selectmode="browse"); frm.pack(fill="both",expand=True)
        self.repeattree.bind("<<TreeviewSelect>>",lambda e:self.repeat_detail())
        self.qtree.bind("<<TreeviewSelect>>",lambda e:self.question_detail())
        self.qtree.bind("<Double-1>",lambda e:self.open_analysis_question())
        self.unittree.bind("<<TreeviewSelect>>",lambda e:self.unit_detail())
        panel=ttk.Frame(f,style="White.TFrame",padding=9); panel.pack(fill="both",pady=(10,8))
        ttk.Label(panel,text="Evidence / source details",style="White.TLabel",font=("Segoe UI",11,"bold")).pack(anchor="w")
        frm,self.analysisdetail=text_box(panel,7); frm.pack(fill="both",expand=True)
        put_text(self.analysisdetail,"Select a repeated question or question index row to see source PDFs.")
        r=ttk.Frame(f); r.pack(fill="x")
        self.button(r,"Open selected question PDF",self.open_analysis_question,side="left")
        ttk.Label(r,text="Lexical matches and parsed marks are estimates. Alternatives can inflate totals.",style="Muted.TLabel",wraplength=560).pack(side="left",padx=10)
    def analyze_from_papers(self):
        ids=self.selected_ids() or [int(i) for i in self.papertree.get_children() if self.rows[int(i)]["document_type"]==QUESTION_PAPER]
        self.show("analysis")
        self.run_analysis([self.rows[i] for i in ids])
    def analyze_all(self):
        self.run_analysis([p for p in self.catalog.all() if p["document_type"]==QUESTION_PAPER])
    def run_analysis(self,papers):
        if not self.guard(): return
        # Count identical files once; process verified/selected readable papers only.
        usable={}
        for p in papers:
            if p["document_type"]==QUESTION_PAPER and p["text"] and not p["error"] and Path(p["path"]).is_file():
                usable.setdefault(p["hash"],p)
        if not usable: return self.error("No readable question papers in this selection. Answer keys and other documents are excluded.")
        profiles=self.catalog.profiles(); threshold=self.threshold.get()
        def done(result):
            self.analysis=result
            for tree in (self.repeattree,self.unittree,self.qtree): tree.delete(*tree.get_children())
            for i,c in enumerate(result["clusters"]): self.repeattree.insert("","end",iid=str(i),values=(c["count"],c["subject"],c["text"]))
            for i,u in enumerate(result["units"]): self.unittree.insert("","end",iid=str(i),values=tuple(u[k] for k in ("subject","unit","questions","marked","marks","institution","program","semester","code")))
            for i,q in enumerate(result["questions"]): self.qtree.insert("","end",iid=str(i),values=(q["subject"],q["year"],q["unit"],q["number"],q["page"],q["marks"] if q["marks"] is not None else "—",q["text"],q["path"]))
            self.summary.set(f'{len(usable)} distinct PDFs  •  {len(result["questions"])} parsed questions  •  {len(result["clusters"])} repeat groups  •  {result["unknown_marks"]} unknown marks  •  {threshold:.0%} threshold')
            put_text(self.analysisdetail,"Select a row to inspect evidence. Review extracted question boundaries and verify similarity, unit labels and marks against original PDFs.")
        self.task("Analyzing questions...",lambda report:build_analysis(list(usable.values()),profiles,threshold),done)
    def repeat_detail(self):
        ids=self.repeattree.selection()
        if self.analysis and ids:
            c=self.analysis["clusters"][int(ids[0])]
            put_text(self.analysisdetail,c["text"]+"\n\n"+"\n\n".join(f'{q["year"]} · Q{q["number"]} · page {q["page"]} · {q["unit"]}\n{q["text"]}\n{q["path"]}' for q in c["items"]))
    def question_detail(self):
        ids=self.qtree.selection()
        if self.analysis and ids:
            q=self.analysis["questions"][int(ids[0])]
            put_text(self.analysisdetail,f'Q{q["number"]} · page {q["page"]} · {q["unit"]} · marks: {q["marks"] if q["marks"] is not None else "unknown"}\n{q["path"]}\n\n{q["text"]}')
    def unit_detail(self):
        ids=self.unittree.selection()
        if self.analysis and ids:
            u=self.analysis["units"][int(ids[0])]
            put_text(self.analysisdetail,f'{u["institution"]} / {u["program"]} / Semester {u["semester"]}\n{u["subject"]}: {u["unit"]}\n{u["questions"]} parsed questions, {u["marked"]} with explicit marks, sum {u["marks"]}\n\nThese are counts across selected distinct PDFs, not exam weightage percentages. Unmarked questions are excluded from the sum.')
    def open_analysis_question(self):
        if not self.analysis: return self.error("Run analysis first.")
        ids=self.qtree.selection()
        if ids: self.safe_open(self.analysis["questions"][int(ids[0])]["path"])
        else: self.error("Select a row in Question index.")
    def export_analysis(self):
        if not self.guard(): return
        if not self.analysis: return self.error("Run analysis first.")
        path=filedialog.asksaveasfilename(parent=self.root,defaultextension=".xlsx",filetypes=[("Excel workbook","*.xlsx")],initialfile="PYQ_Analysis.xlsx")
        if path: self.task("Exporting analysis...",lambda report:analysis_workbook(path,self.analysis),lambda _:messagebox.showinfo("Exported",path,parent=self.root))

    # Move journal
    def build_history(self):
        f=self.views["history"]
        line=ttk.Frame(f); line.pack(fill="x",pady=(0,10))
        self.button(line,"Undo selected batch",self.undo_selected,True,side="left")
        self.button(line,"Reconcile interrupted moves",self.reconcile,side="left",padx=6)
        self.button(line,"Refresh",self.refresh_history,side="right")
        frm,self.historytree=table(f,[("id","ID",50),("batch","Batch",100),("kind","Action",75),("status","Status",105),("reason","Review reason",150),("created","UTC time",170),("source","From",350),("target","To",350)],height=14,selectmode="browse")
        frm.pack(fill="both",expand=True)
        self.historytree.bind("<<TreeviewSelect>>",lambda e:self.history_details())
        panel=ttk.Frame(f,style="White.TFrame",padding=10); panel.pack(fill="both",pady=(10,0))
        ttk.Label(panel,text="Move journal details",style="White.TLabel",font=("Segoe UI",11,"bold")).pack(anchor="w")
        frm,self.historytext=text_box(panel,9); frm.pack(fill="both",expand=True)
        put_text(self.historytext,"No file operations yet.")
        ttk.Label(f,text="Recovery never deletes an ambiguous copy. To resolve an attention entry, inspect both file locations, keep a backup, then reconcile again.",style="Muted.TLabel",wraplength=850).pack(anchor="w",pady=6)
    def refresh_history(self):
        self.history={r["id"]:r for r in self.catalog.journal()}
        self.historytree.delete(*self.historytree.get_children())
        for id,r in self.history.items():
            tag="error" if r["status"] in ("failed","attention") else "moved" if r["status"]=="done" else "review"
            self.historytree.insert("","end",iid=str(id),values=(id,r["batch"][:10],r["kind"],r["status"],r["created"],r["source"],r["target"]),tags=(tag,))
        self.history_details()
    def history_details(self):
        ids=self.historytree.selection()
        if not ids: return put_text(self.historytext,"Select a journal row to inspect its source and destination.")
        j=self.history[int(ids[0])]
        put_text(self.historytext,f'{j["kind"]} · {j["status"]} · {j["created"]}\nBatch {j["batch"]}\n\nFrom: {j["source"]}\nTo: {j["target"]}\n\nSHA-256: {j["hash"]}\n{j["message"]}')
    def undo_selected(self):
        if not self.guard(): return
        ids=self.historytree.selection()
        if not ids: return self.error("Select a completed move row in the batch to undo.")
        j=self.history[int(ids[0])]
        batch=j["batch"]; todo=[r for r in self.history.values() if r["batch"]==batch and r["kind"]=="move" and r["status"]=="done"]
        if not todo: return self.error("No completed moves remain to undo in this batch.")
        if not messagebox.askyesno("Undo batch",f"Move {len(todo)} PDFs back to their original locations? Existing or changed files are protected.",parent=self.root): return
        def done(res):
            count,failures=res
            self.refresh_history(); self.refresh_papers(); self.refresh_stats()
            messagebox.showinfo("Undo result",f"{count} PDFs restored.\n"+"\n".join(failures[:20]),parent=self.root)
        self.task("Undoing move batch...",lambda report:self.catalog.undo_batch(batch,report),done)
    def reconcile(self):
        if not self.guard(): return
        self.task("Checking interrupted moves...",lambda report:self.catalog.reconcile(),lambda _:(self.refresh_history(),self.refresh_papers(),messagebox.showinfo("Journal checked","Only unambiguous entries were resolved. Attention entries require manual inspection.",parent=self.root)))

def launch():
    root=tk.Tk()
    try: VaultApp(root)
    except Exception as e:
        messagebox.showerror("Could not start PYQ Vault",str(e),parent=root); root.destroy(); return
    root.mainloop()
