"""OMSI Tools Sync — Windows desktop GUI, Hungarian."""
from __future__ import annotations
import hashlib,json,os,queue,sys,tempfile,threading,uuid
from datetime import datetime
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
import tkinter as tk
from tkinter import ttk,filedialog,messagebox
from sync_core import CONTENT,Cancelled,Conflict,Plan,public_root,distinct,plan_pair,execute,valid_rel
from cloud import Drive,archive_name,build_archive,unpack_archive

VERSION="0.3.1"
HOME=Path(os.environ.get("LOCALAPPDATA",Path.home()/".local"/"share"))/"OMSITools"/"Sync"
HOME.mkdir(parents=True,exist_ok=True)
CONFIG=HOME/"config.json";BASE=HOME/"baseline.json";BACKUP=HOME/"backups"
def load(p):
    try:return json.loads(p.read_text(encoding="utf-8"))
    except (OSError,ValueError):return {}
def save(p,v):
    tmp=p.with_suffix(".tmp");tmp.write_text(json.dumps(v,indent=2,ensure_ascii=False),encoding="utf-8");os.replace(tmp,p)
def human(n):
    v=float(n)
    for unit in ("B","KiB","MiB","GiB","TiB"):
        if v<1024 or unit=="TiB":return f"{v:,.1f} {unit}".replace(",", " ")
        v/=1024
def folder(text):
    if not text.strip():raise ValueError("Mappa megadása szükséges")
    p=public_root(text)
    if not p.is_dir():raise ValueError(f"A mappa nem található: {p}")
    return p
def baseline_key(a,b):
    return hashlib.sha256("\0".join(sorted([str(a),str(b)])).encode()).hexdigest()
def job_id():return datetime.now().strftime("%Y%m%d-%H%M%S")+"-"+uuid.uuid4().hex[:8]

class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("OMSI Tools · Sync")
        self.geometry("1060x800");self.minsize(890,650)
        self.configure(bg="#eaf0f4")
        self.settings=load(CONFIG);self.baselines=load(BASE)
        self.q=queue.Queue();self.stop=threading.Event();self.busy=False;self.pending=None;self.temp=None
        self.work_buttons=[];self.input_widgets=[];self.transferred=0;self.total_bytes=0
        self.vars={}
        default=str(Path(os.environ.get("OMSI_USER_DIR",str(Path.home()/".openomsi"))))
        for key,val in {"a":"","b":"","pa":default,"pb":"","drive":"","mode":"Drive asztali mappa","direction":"Kétirányú (újabb fájl)","format":"ZIP","cloud_paths":"","archive":""}.items():
            self.vars[key]=tk.StringVar(value=self.settings.get(key,val))
        self.flags={name:tk.BooleanVar(value=self.settings.get("local_"+name,name in CONTENT[:5])) for name in CONTENT}
        self.cloud_flags={name:tk.BooleanVar(value=self.settings.get("cloud_"+name,False)) for name in CONTENT}
        self.profile=tk.BooleanVar(value=self.settings.get("profile",True));self.cloud_profile=tk.BooleanVar(value=self.settings.get("cloud_profile",True))
        self.verify=tk.BooleanVar(value=self.settings.get("verify",True));self.republish=tk.BooleanVar(value=True)
        self.style_ui();self.build();self.protocol("WM_DELETE_WINDOW",self.close)
        self.after(100,self.poll)

    def style_ui(self):
        st=ttk.Style(self);st.theme_use("clam")
        st.configure(".",font=("Segoe UI",10),background="#eaf0f4",foreground="#243540")
        st.configure("TFrame",background="#eaf0f4")
        st.configure("Panel.TFrame",background="#ffffff")
        st.configure("Panel.TLabel",background="#ffffff",foreground="#243540")
        st.configure("Muted.TLabel",background="#ffffff",foreground="#657783",font=("Segoe UI",9))
        st.configure("Header.TLabel",background="#183747",foreground="#f5fbff",font=("Segoe UI Semibold",21))
        st.configure("SubHeader.TLabel",background="#183747",foreground="#b8d5df",font=("Segoe UI",10))
        st.configure("Primary.TButton",background="#146f75",foreground="white",padding=(13,9),font=("Segoe UI Semibold",10))
        st.map("Primary.TButton",background=[("active","#105b61"),("disabled","#b3c5c6")])
        st.configure("TButton",padding=(10,7));st.configure("TNotebook",background="#eaf0f4",borderwidth=0)
        st.configure("TNotebook.Tab",padding=(18,11));st.configure("TCheckbutton",background="#ffffff")
        st.configure("TEntry",fieldbackground="#f5f8fa",padding=5)
        st.configure("TCombobox",fieldbackground="#f5f8fa",padding=5)
        st.configure("Treeview",rowheight=25,fieldbackground="white",background="white",font=("Segoe UI",9))
        st.configure("Treeview.Heading",font=("Segoe UI Semibold",9),padding=5)
        st.configure("Horizontal.TProgressbar",background="#13867b",troughcolor="#cfdce1",borderwidth=0)

    def button(self,frame,text,command,primary=False):
        w=ttk.Button(frame,text=text,command=command,style="Primary.TButton" if primary else "TButton")
        self.work_buttons.append(w);return w
    def panel(self,parent):
        f=ttk.Frame(parent,style="Panel.TFrame",padding=16);f.pack(fill="x",padx=8,pady=7);return f
    def label(self,parent,text):
        return ttk.Label(parent,text=text,style="Panel.TLabel")
    def pathrow(self,parent,label,key):
        row=ttk.Frame(parent,style="Panel.TFrame");row.pack(fill="x",pady=4)
        self.label(row,label).pack(side="left",padx=(0,12));e=ttk.Entry(row,textvariable=self.vars[key]);e.pack(side="left",fill="x",expand=True)
        self.input_widgets.append((e,"normal"))
        w=self.button(row,"Tallózás…",lambda k=key:self.browse(k));w.pack(side="left",padx=(7,0))
    def checks(self,parent,flags):
        row=ttk.Frame(parent,style="Panel.TFrame");row.pack(fill="x",pady=5)
        for i,k in enumerate(CONTENT):
            w=ttk.Checkbutton(row,text=k,variable=flags[k]);w.grid(row=i//4,column=i%4,sticky="w",padx=(0,22),pady=3)
            self.input_widgets.append((w,"normal"))
    def combo(self,parent,key,values,width=27):
        c=ttk.Combobox(parent,textvariable=self.vars[key],values=values,state="readonly",width=width)
        self.input_widgets.append((c,"readonly"));return c
    def build(self):
        hdr=tk.Frame(self,bg="#183747",padx=23,pady=14);hdr.pack(fill="x")
        ttk.Label(hdr,text="OMSI Tools  /  Sync",style="Header.TLabel").pack(anchor="w")
        ttk.Label(hdr,text="Helyi tartalmak · OpenOMSI ↔ neoOMSI · Google Drive",style="SubHeader.TLabel").pack(anchor="w")
        tk.Label(hdr,text="v"+VERSION,bg="#183747",fg="#b8d5df",font=("Segoe UI",10)).place(relx=1,rely=0,x=-5,y=6,anchor="ne")
        nb=ttk.Notebook(self);nb.pack(fill="x",padx=13,pady=(8,0))
        local=ttk.Frame(nb);cloud=ttk.Frame(nb);nb.add(local,text="  Helyi szinkron  ");nb.add(cloud,text="  Google Drive  ");engines=ttk.Frame(nb);nb.add(engines,text="  OpenOMSI ↔ neoOMSI  ");ep=self.panel(engines);self.label(ep,"Mezőszintű, kétirányú beállításszinkron: helyi és aszinkron Drive eseménycsere.").pack(anchor="w");self.button(ep,"Motorbeállítások szinkronizálása",self.engine_window,True).pack(anchor="w",pady=10);self.label(ep,"Az útvonalak, a vezérlők és a GPU-függő értékek alapból gépfüggők.").pack(anchor="w")
        p=self.panel(local);self.pathrow(p,"A · OMSI-mappa", "a");self.pathrow(p,"B · OMSI-mappa", "b")
        self.label(p,"Szinkronizálandó tartalmak").pack(anchor="w",pady=(5,0));self.checks(p,self.flags)
        row=ttk.Frame(p,style="Panel.TFrame");row.pack(fill="x");self.label(row,"Irány").pack(side="left",padx=(0,10))
        self.combo(row,"direction",["Kétirányú (újabb fájl)","A → B (forrás elsőbbsége)","B → A (forrás elsőbbsége)"]).pack(side="left")
        w=ttk.Checkbutton(row,text="Pontos tartalom-ellenőrzés (SHA-256)",variable=self.verify);w.pack(side="right");self.input_widgets.append((w,"normal"))
        p=self.panel(local);w=ttk.Checkbutton(p,text="OpenOMSI-profilok és beállítások összefésülése",variable=self.profile);w.pack(anchor="w");self.input_widgets.append((w,"normal"))
        self.pathrow(p,"A · profil-mappa","pa");self.pathrow(p,"B · profil-mappa","pb")
        row=ttk.Frame(local,padding=(15,3,15,7));row.pack(fill="x")
        self.button(row,"Elemzés / előnézet",self.local_preview,True).pack(side="left")
        ttk.Label(row,text="A profilok mindig kétirányúan egyesülnek. Törlés nincs.").pack(side="left",padx=14)
        p=self.panel(cloud)
        self.label(p,"Drive-kapcsolat").pack(anchor="w")
        row=ttk.Frame(p,style="Panel.TFrame");row.pack(fill="x",pady=4)
        self.combo(row,"mode",["Drive asztali mappa","rclone (közvetlen online)"]).pack(side="left")
        self.combo(row,"format",["ZIP","7z (7-Zip szükséges)"],22).pack(side="right")
        self.pathrow(p,"Drive mappa / remote:útvonal","drive")
        ttk.Label(p,text="A helyi szinkron A oldali OMSI- és profil-mappáit használja.",style="Muted.TLabel").pack(anchor="w")
        self.checks(p,self.cloud_flags)
        w=ttk.Checkbutton(p,text="OpenOMSI-profil és beállítások (ajánlott)",variable=self.cloud_profile);w.pack(anchor="w");self.input_widgets.append((w,"normal"))
        self.label(p,"Opcionális almappák (; elválasztó, pl. Maps/Berlin;Vehicles/MAN_SD200)").pack(anchor="w",pady=(5,0))
        e=ttk.Entry(p,textvariable=self.vars["cloud_paths"]);e.pack(fill="x",pady=4);self.input_widgets.append((e,"normal"))
        row=ttk.Frame(p,style="Panel.TFrame");row.pack(fill="x",pady=5)
        self.button(row,"Mentési előnézet",self.cloud_backup,True).pack(side="left")
        self.button(row,"Drive-lista frissítése",self.cloud_list).pack(side="right")
        row=ttk.Frame(p,style="Panel.TFrame");row.pack(fill="x",pady=5)
        self.archive_combo=self.combo(row,"archive",[],65);self.archive_combo.pack(side="left",fill="x",expand=True)
        self.button(row,"Letöltés / előnézet",self.cloud_restore).pack(side="right",padx=(8,0))
        w=ttk.Checkbutton(p,text="Összefésülés után új snapshot feltöltése",variable=self.republish);w.pack(anchor="w");self.input_widgets.append((w,"normal"))
        # Always-visible activity and explicit apply/cancel.
        status=ttk.Frame(self,padding=(15,7));status.pack(fill="x")
        self.stage=tk.StringVar(value="Készen áll");self.metrics=tk.StringVar(value="0 fájl · 0 B")
        ttk.Label(status,textvariable=self.stage,font=("Segoe UI Semibold",13)).pack(side="left")
        ttk.Label(status,textvariable=self.metrics).pack(side="right")
        self.bar=ttk.Progressbar(self,mode="determinate",maximum=100);self.bar.pack(fill="x",padx=15,pady=(0,8))
        table=ttk.Frame(self,padding=(15,0));table.pack(fill="both",expand=True)
        self.tree=ttk.Treeview(table,columns=("side","file","size","reason"),show="headings",height=6)
        for k,t,w in (("side","Cél",55),("file","Fájl / művelet",380),("size","Méret",105),("reason","Döntés",290)):
            self.tree.heading(k,text=t);self.tree.column(k,width=w,stretch=k in ("file","reason"))
        sy=ttk.Scrollbar(table,orient="vertical",command=self.tree.yview);self.tree.configure(yscrollcommand=sy.set);sy.pack(side="right",fill="y");self.tree.pack(fill="both",expand=True)
        self.tree.tag_configure("conflict",foreground="#a34a24")
        ctl=ttk.Frame(self,padding=(15,6));ctl.pack(fill="x")
        self.apply_btn=ttk.Button(ctl,text="Jóváhagyás és végrehajtás",style="Primary.TButton",command=self.apply,state="disabled");self.apply_btn.pack(side="left")
        self.cancel_btn=ttk.Button(ctl,text="Megszakítás",command=self.cancel,state="disabled");self.cancel_btn.pack(side="left",padx=8)
        ttk.Button(ctl,text="Biztonsági mentések",command=lambda:self.open_folder(BACKUP)).pack(side="right")
        self.log=tk.Text(self,height=5,font=("Consolas",9),bg="#203440",fg="#e2edf0",insertbackground="white",relief="flat",state="disabled",wrap="word")
        self.log.pack(fill="x",padx=15,pady=(0,10))
        for v in list(self.vars.values())+list(self.flags.values())+list(self.cloud_flags.values())+[self.profile,self.cloud_profile,self.verify,self.republish]:
            v.trace_add("write",self.changed)

    def engine_window(self):
        from engine_ui import EngineWindow
        if getattr(self,"eng_win",None) and self.eng_win.winfo_exists(): self.eng_win.lift();return
        self.eng_win=EngineWindow(self,HOME)

    def changed(self,*_):
        if not self.busy and self.pending:
            self.clear_pending();self.stage.set("Beállítás változott · új előnézet szükséges")
    def browse(self,key):
        p=filedialog.askdirectory(initialdir=self.vars[key].get() if Path(self.vars[key].get()).is_dir() else str(Path.home()))
        if p:self.vars[key].set(p)
    def open_folder(self,p):
        p.mkdir(parents=True,exist_ok=True)
        if os.name=="nt":os.startfile(str(p))
        else:messagebox.showinfo("Mappa",str(p))
    def emit(self,kind,value):self.q.put((kind,value))
    def msg(self,s):self.emit("log",s)
    def progress(self,n):self.emit("bytes",n)
    def clear_pending(self):
        self.pending=None
        if self.temp:self.temp.cleanup();self.temp=None
        self.apply_btn.configure(state="disabled")
    def config(self):
        d={k:v.get() for k,v in self.vars.items() if k!="archive"}
        d.update({"local_"+k:v.get() for k,v in self.flags.items()});d.update({"cloud_"+k:v.get() for k,v in self.cloud_flags.items()})
        d.update(profile=self.profile.get(),cloud_profile=self.cloud_profile.get(),verify=self.verify.get())
        save(CONFIG,d);return d
    def run(self,fn,stage,clear=True):
        if self.busy:return
        if clear:self.clear_pending();self.tree.delete(*self.tree.get_children())
        self.busy=True;self.stop.clear();self.stage.set(stage);self.transferred=0;self.metrics.set("Feldolgozás…")
        self.bar.configure(mode="indeterminate");self.bar.start(12)
        for w in self.work_buttons:w.configure(state="disabled")
        for w,s in self.input_widgets:w.configure(state="disabled")
        self.apply_btn.configure(state="disabled");self.cancel_btn.configure(state="normal")
        def work():
            try:self.emit("result",fn())
            except Cancelled:self.emit("error","Megszakítva. A már elkészült fájlok és mentések megmaradtak.")
            except Exception as e:self.emit("error",str(e))
            finally:self.emit("done",None)
        threading.Thread(target=work,daemon=True).start()
    def poll(self):
        try:
            while True:
                k,v=self.q.get_nowait()
                if k=="log":self.log.configure(state="normal");self.log.insert("end",v+"\n");self.log.see("end");self.log.configure(state="disabled")
                elif k=="bytes":
                    self.transferred+=v;self.metrics.set(f"{human(self.transferred)} feldolgozva")
                    if self.total_bytes:
                        self.bar.stop();self.bar.configure(mode="determinate",value=min(100,self.transferred/self.total_bytes*100))
                elif k=="result":self.handle(v)
                elif k=="error":self.stage.set("Művelet nem zárult le");self.msg("HIBA · "+v);messagebox.showwarning("OMSI Sync",v);self.clear_pending()
                elif k=="done":
                    self.busy=False;self.bar.stop();self.bar.configure(mode="determinate")
                    for w in self.work_buttons:w.configure(state="normal")
                    for w,s in self.input_widgets:w.configure(state=s)
                    self.cancel_btn.configure(state="disabled")
                    if self.pending:self.apply_btn.configure(state="normal")
        except queue.Empty:pass
        self.after(100,self.poll)
    def handle(self,result):
        kind=result["kind"]
        if kind=="list":
            names=result["names"];self.archive_combo.configure(values=names)
            self.vars["archive"].set(names[0] if names else "");self.stage.set(f"{len(names)} Drive-snapshot")
            return
        if kind=="completed":
            self.stage.set(result["text"]);self.bar.configure(value=100 if not result.get("errors") else 0)
            self.clear_pending();return
        self.pending=result;self.temp=result.get("temp")
        self.tree.delete(*self.tree.get_children())
        count=total=conflicts=0
        for plan in result.get("plans",[]):
            count+=len(plan.ops);total+=plan.total;conflicts+=len(plan.conflicts)
            for op in plan.ops:self.tree.insert("","end",values=(op.side,op.rel,human(op.size),op.reason))
            for f in plan.conflicts:self.tree.insert("","end",values=("!",f,"","Ütközés – nem módosítjuk"),tags=("conflict",))
        if kind=="backup":
            count=result["count"];total=result["size"]
            self.tree.insert("","end",values=("Drive",f"{count} kiválasztott fájl",human(total),"Új, tömörített snapshot"))
        self.total_bytes=total;self.metrics.set(f"{count:,} művelet · {human(total)} · {conflicts} ütközés");self.stage.set("Előnézet kész · jóváhagyásra vár")
        self.bar.configure(value=0)
    def local_preview(self):
        try:
            d=self.config();selected=[k for k,v in self.flags.items() if v.get()];profile=self.profile.get()
            dirs=[]
            if selected:dirs.append(("content",folder(d["a"]),folder(d["b"])))
            if profile:dirs.append(("profile",folder(d["pa"]),folder(d["pb"])))
            if not dirs:raise ValueError("Válassz tartalmat vagy profilt")
            for kind,a,b in dirs:distinct(a,b)
            direction=["both","a2b","b2a"][["Kétirányú (újabb fájl)","A → B (forrás elsőbbsége)","B → A (forrás elsőbbsége)"].index(d["direction"])]
            verify=self.verify.get()
        except Exception as e:messagebox.showerror("Beállítás",str(e));return
        def fn():
            plans=[]
            for kind,a,b in dirs:
                key=baseline_key(a,b)
                p=plan_pair(a,b,kind,selected,direction if kind=="content" else "both",verify if kind=="content" else True,
                            self.baselines.get(key,{}),self.stop.is_set,self.msg)
                if kind=="profile":p.state_key=key
                plans.append(p)
            return {"kind":"local","plans":plans}
        self.total_bytes=0;self.run(fn,"Fájllista és különbségek elemzése")
    def cloud_params(self):
        d=self.config();roots={};selected=[k for k,v in self.cloud_flags.items() if v.get()]
        sub=[x.strip().replace("\\","/").rstrip("/") for x in d["cloud_paths"].split(";") if x.strip()]
        for x in sub:
            valid_rel(x)
            if x.split("/")[0].casefold() not in {k.casefold() for k in selected}:raise ValueError("Az almappa felső kategóriáját is jelöld be: "+x)
        # When subpaths are provided, they narrow only their own category.
        filters=[k for k in selected if not any(x.split("/")[0].casefold()==k.casefold() for x in sub)]+sub
        if selected:roots["content"]=folder(d["a"])
        if self.cloud_profile.get():roots["profile"]=folder(d["pa"])
        if not roots:raise ValueError("Válassz feltöltendő/szinkronizálandó tartalmat")
        if d["mode"]=="Drive asztali mappa":
            dest=folder(d["drive"])
            for p in roots.values():distinct(p,dest)
        return d,roots,filters
    def drive(self,d):
        return Drive(d["drive"],"folder" if d["mode"]=="Drive asztali mappa" else "rclone",self.stop.is_set,self.msg)
    def cloud_list(self):
        d=self.config()
        self.total_bytes=0;self.run(lambda:{"kind":"list","names":self.drive(d).list()},"Drive snapshotok keresése")
    def cloud_backup(self):
        try:d,roots,filters=self.cloud_params()
        except Exception as e:messagebox.showerror("Beállítás",str(e));return
        def fn():
            from sync_core import scan
            self.drive(d);count=size=0
            for kind,root in roots.items():
                entries=scan(root,kind,filters if kind=="content" else (),self.stop.is_set,self.msg)
                if entries.blocked: raise Conflict("Ütköző tartalmú fájlok: teljes snapshot nem készíthető, előbb oldd fel a naplózott ütközéseket.")
                count+=len(entries);size+=sum(e.size for e in entries.values())
            if not count:raise ValueError("Nincs menthető fájl")
            return {"kind":"backup","count":count,"size":size,"d":d,"roots":roots,"filters":filters}
        self.total_bytes=0;self.run(fn,"Mentendő fájlok felmérése")
    def cloud_restore(self):
        try:
            d,roots,filters=self.cloud_params();name=self.vars["archive"].get();publish=self.republish.get()
            if not name:raise ValueError("Frissítsd a listát, majd válassz snapshotot.")
        except Exception as e:messagebox.showerror("Beállítás",str(e));return
        def fn():
            temp=tempfile.TemporaryDirectory(prefix="omsisync-");td=Path(temp.name)
            try:
                local=td/name;drive=self.drive(d);drive.get(name,local)
                extracted=td/"data";extracted.mkdir()
                manifest=unpack_archive(local,extracted,self.stop.is_set,self.msg,self.progress);plans=[]
                for kind,root in roots.items():
                    remote=extracted/kind
                    if remote.is_dir():
                        plans.append(plan_pair(root,remote,kind,filters,prior={},cancel=self.stop.is_set,log=self.msg,write_sides=("A",)))
                    else:self.msg(f"A snapshotban nincs {kind} tartalom")
                return {"kind":"restore","plans":plans,"d":d,"roots":roots,"filters":filters,"republish":publish,"temp":temp}
            except BaseException:temp.cleanup();raise
        self.total_bytes=0;self.run(fn,"Letöltés és SHA-256 ellenőrzés")
    def publish(self,d,roots,filters):
        with tempfile.TemporaryDirectory(prefix="omsisync-out-") as td:
            path=Path(td)/archive_name("7z" if d["format"].startswith("7z") else "zip")
            build_archive(path,roots,filters,self.stop.is_set,self.msg,self.progress)
            self.drive(d).put(path);self.msg("Snapshot: "+path.name)
    def apply(self):
        if not self.pending:return
        p=self.pending
        if not messagebox.askyesno("Végrehajtás","Bezártad az OMSI és OpenOMSI játékot, illetve launchert mindkét oldalon? A meglévő fájlokról biztonsági mentés készül. A törlések nem kerülnek át."):return
        def fn():
            if p["kind"]=="backup":
                self.publish(p["d"],p["roots"],p["filters"]);return {"kind":"completed","text":"Tömörített snapshot átadva"}
            job=job_id();n=0;errors=[];conflicts=[]
            for i,plan in enumerate(p["plans"]):
                done,err=execute(plan,BACKUP,job+f"-{i}",self.stop.is_set,self.msg,self.progress);n+=done;errors+=err;conflicts+=plan.conflicts
                if plan.state_key and not err and not plan.conflicts:
                    self.baselines[plan.state_key]=plan.baseline;save(BASE,self.baselines)
            if p["kind"]=="restore" and p["republish"] and not errors and not conflicts:
                self.publish(p["d"],p["roots"],p["filters"])
            return {"kind":"completed","text":f"{n} fájl kész · {len(errors)} hiba · {len(conflicts)} kihagyott ütközés","errors":errors+conflicts}
        self.transferred=0;self.run(fn,"Szinkronizálás / biztonsági mentés",clear=False)
    def cancel(self):self.stop.set();self.stage.set("Megszakítás folyamatban…")
    def close(self):
        if getattr(self,"eng_win",None) and self.eng_win.winfo_exists(): self.eng_win.close();return
        if self.busy:
            if messagebox.askyesno("Futó művelet","Megszakítod a műveletet?"):self.cancel()
            return
        self.clear_pending();self.destroy()
if __name__=="__main__":
    app=App()
    if "--smoke-test" in sys.argv:
        app.update_idletasks();app.destroy()
    else:app.mainloop()

