"""GUI for causal engine-settings sync; embedded in the existing Sync application."""
import os, json, queue, threading
from pathlib import Path
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
from engine_sync import preview, apply, resolve, atomic, read_bytes, FIELDS
from sync_core import public_root

class EngineWindow(tk.Toplevel):
    def __init__(self,parent,home):
        super().__init__(parent);self.title('OMSI Sync 0.3.0 · OpenOMSI ↔ neoOMSI');self.geometry('1050x760');self.minsize(820,580)
        self.home=Path(home)/'EngineSync';self.conf=self.home/'ui.json';self.pending=None;self.busy=False;self.revision=0;self.request_revision=0;self.cancel=threading.Event();self.q=queue.Queue()
        defaults={'open':str(Path(os.environ.get('OMSI_USER_DIR',Path.home()/'.openomsi'))/'settings.cfg'),
                  'neo':str(Path(os.environ.get('APPDATA',Path.home()))/'neoOMSI'/'settings.toml'),
                  'drive':'','group':'OMSI','cloud':False,'local':False,'open_on':True,'neo_on':True}
        if self.conf.exists():
            try:defaults.update(json.loads(read_bytes(self.conf)))
            except Exception as e:messagebox.showwarning('Beállítás',str(e),parent=self)
        self.v={k:(tk.BooleanVar(self,value=v) if type(v) is bool else tk.StringVar(self,value=v)) for k,v in defaults.items() if k in ('open','neo','drive','group','cloud','local','open_on','neo_on')}
        frame=ttk.Frame(self,padding=14);frame.pack(fill='both',expand=True)
        ttk.Label(frame,text='Beállítások szinkronizálása',font=('Segoe UI Semibold',18)).pack(anchor='w')
        ttk.Label(frame,text='A módosítások mezőnként követhetők. A hardverprofilok, vezérlők és útvonalak nem kerülnek át automatikusan.',wraplength=950).pack(anchor='w',pady=(0,8))
        for key,label in [('open','OpenOMSI settings.cfg'),('neo','neoOMSI settings.toml'),('drive','Google Drive helyi, tükrözött mappa')]:
            row=ttk.Frame(frame);row.pack(fill='x',pady=3)
            if key!='drive':ttk.Checkbutton(row,text=label,variable=self.v[key+'_on'],width=25).pack(side='left')
            else:ttk.Label(row,text=label,width=29).pack(side='left')
            ttk.Entry(row,textvariable=self.v[key]).pack(side='left',fill='x',expand=True)
            ttk.Button(row,text='Tallózás',command=lambda k=key:self.browse(k)).pack(side='left',padx=4)
        row=ttk.Frame(frame);row.pack(fill='x',pady=5)
        ttk.Label(row,text='Közös profil (mindkét gépen ugyanaz):').pack(side='left')
        ttk.Entry(row,textvariable=self.v['group'],width=16).pack(side='left',padx=8)
        ttk.Checkbutton(row,text='Drive eseménycsere',variable=self.v['cloud']).pack(side='left',padx=5)
        ttk.Checkbutton(row,text='Grafika és helyi hang/kamera is',variable=self.v['local']).pack(side='left')
        ttk.Label(frame,text='A Drive kikapcsolva is használható: az előzmény helyben marad, később feltölthető. Eltérő első indítási értékekhez válassz forrást.',wraplength=950).pack(anchor='w')
        row=ttk.Frame(frame);row.pack(fill='x',pady=6)
        self.refresh=ttk.Button(row,text='Elemzés / előnézet',command=self.analyze);self.refresh.pack(side='left')
        self.do=ttk.Button(row,text='Jóváhagyás és szinkron',command=self.execute,state='disabled');self.do.pack(side='left',padx=5)
        self.stop=ttk.Button(row,text='Megszakítás',command=self.cancel.set,state='disabled');self.stop.pack(side='left')
        ttk.Button(row,text='Mentések',command=self.open_backups).pack(side='right')
        self.stat=tk.StringVar(self,value='Készen áll');ttk.Label(frame,textvariable=self.stat,wraplength=950).pack(anchor='w',pady=3)
        table=ttk.Frame(frame);table.pack(fill='both',expand=True)
        self.tree=ttk.Treeview(table,columns=('key','open','neo','decision'),show='headings',selectmode='browse')
        for k,title,width in [('key','Beállítás',220),('open','OpenOMSI',120),('neo','neoOMSI',120),('decision','Tervezett művelet / konfliktus',350)]:
            self.tree.heading(k,text=title);self.tree.column(k,width=width)
        y=ttk.Scrollbar(table,orient='vertical',command=self.tree.yview);self.tree.configure(yscrollcommand=y.set);y.pack(side='right',fill='y');self.tree.pack(fill='both',expand=True)
        self.tree.tag_configure('conflict',foreground='#a34a24')
        row=ttk.Frame(frame);row.pack(fill='x',pady=6)
        self.choice=ttk.Combobox(row,state='readonly',width=22);self.choice.pack(side='left')
        ttk.Button(row,text='Kijelölt ütközés feloldása',command=self.choose).pack(side='left',padx=5)
        ttk.Button(row,text='Minden ütközés: OpenOMSI',command=lambda:self.choose_all('open')).pack(side='left',padx=5)
        ttk.Button(row,text='Minden ütközés: neoOMSI',command=lambda:self.choose_all('neo')).pack(side='left',padx=5)
        self.tree.bind('<<TreeviewSelect>>',self.selected)
        for v in self.v.values():v.trace_add('write',self.invalidate)
        self.protocol('WM_DELETE_WINDOW',self.close);self.transient(parent);self.grab_set();self.after(100,self.poll)
    def browse(self,k):
        p=filedialog.askdirectory(parent=self) if k=='drive' else filedialog.askopenfilename(parent=self,filetypes=[('Beállítások','*.cfg *.toml'),('Összes','*.*')])
        if p:self.v[k].set(p)
    def open_backups(self):
        p=self.home/'backups';p.mkdir(parents=True,exist_ok=True)
        if os.name=='nt':os.startfile(str(p))
        else:messagebox.showinfo('Mentések',str(p),parent=self)
    def invalidate(self,*_):
        self.revision+=1
        if not self.busy:self.pending=None;self.do.configure(state='disabled');self.stat.set('Beállítás változott · új előnézet szükséges')
    def start(self,fn):
        self.busy=True;self.request_revision=self.revision;self.cancel.clear();self.refresh.configure(state='disabled');self.do.configure(state='disabled');self.stop.configure(state='normal')
        def work():
            try:self.q.put(('ok',fn()))
            except Exception as e:self.q.put(('error',str(e)))
        threading.Thread(target=work,daemon=True).start()
    def analyze(self):
        if self.busy:return
        try:
            d={k:v.get() for k,v in self.v.items()};paths={k:Path(d[k]) for k in ('open','neo') if d[k+'_on']}
            if not paths:raise ValueError('Válassz legalább egy motort')
            if d['cloud'] and not d['drive'].strip():raise ValueError('Drive mappa szükséges')
            atomic(self.conf,json.dumps(d,ensure_ascii=False).encode());self.pending=None;self.stat.set('Előzmények és konfigurációk ellenőrzése…')
            self.start(lambda:preview(paths,self.home,d['group'],Path(d['drive']) if d['cloud'] else None,d['local'],self.cancel.is_set))
        except Exception as e:messagebox.showerror('Elemzés',str(e),parent=self)
    def poll(self):
        try:
            k,result=self.q.get_nowait();self.busy=False;self.refresh.configure(state='normal');self.stop.configure(state='disabled')
            if k=='error':
                self.pending=None;self.stat.set('Nem zárult le. Új elemzés szükséges.');messagebox.showerror('OMSI Sync',result,parent=self)
            elif isinstance(result,dict):
                self.pending=None;self.stat.set(f"{result['changed']} módosított érték · {result['conflicts']} nyitott konfliktus · {result['cloud_events']} esemény helyi Drive-mappába átadva. Az internetes feltöltést a Drive kliensben ellenőrizd.")
            elif self.revision!=self.request_revision:self.pending=None;self.stat.set('Beállítás változott · új előnézet szükséges')
            else:self.pending=result;self.draw()
        except queue.Empty:pass
        self.after(100,self.poll)
    def draw(self):
        p=self.pending
        if not p:return
        self.tree.delete(*self.tree.get_children())
        for key in sorted(set(p.conflicts)|{k for v in p.updates.values() for k in v}):
            vals=[p.values.get(e,{}).get(key,'—') for e in ('open','neo')]
            if key in p.conflicts:decision='ÜTKÖZÉS: '+', '.join(map(str,p.conflicts[key]));tag='conflict'
            else:decision='; '.join(e+' → '+str(v[key]) for e,v in p.updates.items() if key in v);tag=''
            self.tree.insert('','end',iid=key,values=(key,*vals,decision),tags=(tag,))
        self.stat.set(f'{sum(map(len,p.updates.values()))} tervezett módosítás · {len(p.conflicts)} ütközés (kihagyva, ha nem oldod fel) · {len(p.state["events"])} előzmény')
        self.do.configure(state='normal')
    def selected(self,*_):
        key=next(iter(self.tree.selection()),None)
        vals=self.pending.conflicts.get(key,[]) if self.pending else []
        self.choices=list(dict.fromkeys(vals));self.choice.configure(values=[str(x) for x in self.choices]);self.choice.set('')
        if vals:self.choice.current(0)
    def choose(self):
        if self.busy or not self.pending:return
        key=next(iter(self.tree.selection()),None);i=self.choice.current()
        if key in self.pending.conflicts and i>=0:
            resolve(self.pending,key,self.choices[i]);self.draw()
    def choose_all(self,engine):
        if self.busy or not self.pending:return
        if not messagebox.askyesno('Ütközések',f'Az összes ütközésnél a jelenlegi {engine} érték legyen a döntés, ahol létezik?',parent=self):return
        for key in list(self.pending.conflicts):
            val=self.pending.values.get(engine,{}).get(key)
            if val in self.pending.conflicts[key]:resolve(self.pending,key,val)
        self.draw()
    def execute(self):
        if self.busy or not self.pending:return
        if self.revision!=self.request_revision:self.invalidate();return
        if not messagebox.askyesno('Jóváhagyás','Mindkét játék és launcher be van zárva? A program mentést készít. A feloldatlan ütközéseket nem írja felül.',parent=self):return
        p=self.pending;self.stat.set('Szinkronizáció, mentés és eseménycsere…');self.start(lambda:apply(p,self.home/'backups',self.cancel.is_set))
    def close(self):
        if self.busy:self.cancel.set();return
        self.grab_release();self.destroy()
