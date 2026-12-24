"""OMSI Tools Sync: non-destructive, cancellable file and profile synchronisation."""
from __future__ import annotations
import hashlib, json, os, re, shutil, stat, tempfile, time
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath
from typing import Callable

CONTENT = ("Maps", "Splines", "Sceneryobjects", "Vehicles", "Weather", "Drivers", "Personnel")
PROFILE_FILES = {"settings.cfg", "seats.cfg", "graphics_profiles.json"}
PROFILE_DIRS = {"inputs", "graphics_profiles", "sessions"}
CHUNK = 4 * 1024 * 1024
REPARSE = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)
class Cancelled(Exception): pass
class Conflict(Exception): pass

def noop(*args): pass
def check(cancel):
    if cancel(): raise Cancelled("Megszakítva")
def is_link(p):
    s = p.lstat()
    return p.is_symlink() or bool(getattr(s, "st_file_attributes", 0) & REPARSE)
def valid_rel(rel):
    p = PurePosixPath(rel)
    if not rel or '\\' in rel or p.is_absolute() or any(
        x in ("", ".", "..") or x.rstrip(". ") != x or re.search(r'[<>:"|?*\x00-\x1f]', x)
        or re.fullmatch(r"(?i)(CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9])(?:\..*)?", x)
        for x in rel.split("/")):
        raise ValueError(f"Nem biztonságos elérési út: {rel}")
    return p
def safe(root, rel):
    p = root
    for part in valid_rel(rel).parts:
        p = p / part
        if os.path.lexists(p) and is_link(p): raise ValueError(f"Link/junction kihagyva: {p}")
    return p
def public_root(value):
    p = Path(value).expanduser().absolute()
    for x in (p, *p.parents):
        if os.path.lexists(x) and is_link(x): raise ValueError(f"Nem használható link/junction gyökér: {x}")
    return p.resolve()
def distinct(a,b):
    if a==b or a in b.parents or b in a.parents: raise ValueError("A két mappa nem lehet azonos vagy egymásba ágyazott.")
def stamp(p):
    s=p.stat()
    if not stat.S_ISREG(s.st_mode): raise ValueError(f"Nem közönséges fájl: {p}")
    return (s.st_size,s.st_mtime_ns)
def sha(p,cancel=lambda:False):
    h=hashlib.sha256()
    with p.open("rb") as f:
        while b:=f.read(CHUNK): check(cancel); h.update(b)
    return h.hexdigest()
@dataclass(frozen=True)
class Entry:
    path: Path
    rel: str
    size: int
    ns: int
    def read(self):
        if stamp(self.path)!=(self.size,self.ns): raise Conflict(f"Időközben változott: {self.path}")
        if self.size>32*1024*1024: raise Conflict(f"Túl nagy konfiguráció: {self.path}")
        return self.path.read_bytes()

def make_entry(p,rel):
    size,ns=stamp(p);return Entry(p,rel,size,ns)
def allowed(rel,kind,selected=()):
    parts=valid_rel(rel).parts; first=parts[0].casefold()
    if kind=="content":
        return first in {x.casefold() for x in CONTENT} and len(parts)>1 and (
            not selected or any(rel.casefold()==x.casefold() or rel.casefold().startswith(x.casefold()+"/") for x in selected))
    if len(parts)==1:return first in PROFILE_FILES
    if first=="inputs":
        return (len(parts)==2 and parts[1].casefold() in {"keyboard.cfg","gamectrler.cfg","profiles.json"}) or (
            len(parts)==4 and parts[1].casefold()=="profiles" and parts[3].casefold() in {"keyboard.cfg","gamectrler.cfg"})
    if first in {"graphics_profiles","sessions"}:
        return len(parts)==2 and parts[-1].casefold().endswith(".json")
    return False

class ScanResult(dict):
    def __init__(self):
        super().__init__();self.blocked={};self.aliases={}
def scan(root,kind,selected=(),cancel=lambda:False,log=noop):
    if not root.is_dir():raise ValueError(f"Nem létező mappa: {root}")
    result=ScanResult()
    groups={}
    roots={x.casefold() for x in CONTENT} if kind=="content" else PROFILE_FILES|PROFILE_DIRS
    for top in root.iterdir():
        check(cancel)
        if top.name.casefold() not in roots: continue
        if is_link(top):log(f"Kihagyott link/junction: {top}");continue
        iterable=[top] if top.is_file() else walk(top,cancel,log)
        for p in iterable:
            check(cancel);rel=p.relative_to(root).as_posix()
            if not allowed(rel,kind,selected): continue
            key=rel.casefold()
            groups.setdefault(key,[]).append(make_entry(p,rel))
    for key,entries in groups.items():
        check(cancel)
        entries.sort(key=lambda e:e.rel)
        first=entries[0]
        if len(entries)>1:
            names=[e.rel for e in entries]
            if all(same(first,e,cancel,True) for e in entries[1:]):
                result.aliases[key]=names
                log("Azonos tartalmú névaliasok (eredetiek megmaradnak): "+", ".join(names))
            else:
                result.blocked[key]=names
                log("Eltérő tartalmú névütközés – zárolt, eredetiek érintetlenek: "+", ".join(names))
                continue
        result[key]=first
    log(f"{root} · {len(result):,} fájl".replace(","," "))
    return result

def walk(root,cancel,log):
    # Never follow symbolic links or Windows directory junctions.
    def err(e): raise e
    for base,dirs,files in os.walk(root,followlinks=False,onerror=err):
        check(cancel); b=Path(base)
        for d in list(dirs):
            if is_link(b/d):dirs.remove(d);log(f"Kihagyott link/junction: {b/d}")
        for n in files:
            p=b/n
            if is_link(p):log(f"Kihagyott link: {p}");continue
            yield p

def same(a,b,cancel,verify=True):
    if a is None or b is None or a.size!=b.size:return False
    if a.path==b.path:return True
    if not verify and a.ns==b.ns:return True
    return sha(a.path,cancel)==sha(b.path,cancel)
def decode(data):
    for enc in ("utf-8-sig","cp1252"):
        try:return data.decode(enc),enc
        except UnicodeDecodeError:pass
    raise Conflict("Ismeretlen szövegkódolás")
def encode(text,enc):
    try:return text.encode("utf-8" if enc=="utf-8-sig" else enc)
    except UnicodeEncodeError:return text.encode("utf-8")

def choose(a,b,base,na,nb,key):
    if a==b:return a
    if a is None:return b
    if b is None:return a
    if base is not None:
        if a==base:return b
        if b==base:return a
    if na==nb:raise Conflict(f"Azonos időbélyegű, eltérő érték: {key}")
    return a if na>nb else b

def merge_map(a,b,base,na,nb):
    out={}
    for k in sorted(a.keys()|b.keys()):
        x,y=a.get(k),b.get(k);old=(base or {}).get(k)
        if isinstance(x,dict) and isinstance(y,dict):out[k]=merge_map(x,y,old if isinstance(old,dict) else {},na,nb)
        else:out[k]=choose(x,y,old,na,nb,k)
    return out

def settings_map(text):
    values={}
    for line in text.splitlines():
        if line.strip().startswith(("#",";")) or not line.strip():continue
        if "=" not in line:raise Conflict("Nem várt settings.cfg sor; kézi ellenőrzés szükséges")
        k,v=line.split("=",1);key=k.strip().lower()
        if not key or key in values:raise Conflict(f"Ismétlődő vagy üres beállításkulcs: {key}")
        values[key]=v.strip()
    return values

def device_blocks(text):
    markers=list(re.finditer(r"(?mi)^\s*\[ctrl\][ \t]*\r?$",text))
    if not markers:
        if text.strip():raise Conflict("Nem ismert gamectrler.cfg formátum")
        return "",[]
    prefix=text[:markers[0].start()]
    devices=[]
    for i,m in enumerate(markers):
        raw=text[m.start():markers[i+1].start() if i+1<len(markers) else len(text)].strip()
        lines=raw.splitlines()
        if len(lines)<3 or not lines[1].strip():raise Conflict("Hiányos [ctrl] blokk")
        name=lines[1].strip().casefold()
        guid=re.search(r"(?mi)^\s*\[openOMSI\.GUID\][ \t]*\r?\n([^\r\n]+)",raw)
        ident=guid.group(1).strip().lower().strip("{}") if guid else ""
        if ident.startswith("["):raise Conflict("Érvénytelen GUID")
        devices.append((name,ident,raw.replace("\r\n","\n")))
    return prefix,devices

def controller_maps(a,b):
    pa,aa=device_blocks(a);pb,bb=device_blocks(b)
    guids={}
    for name,g,_ in aa+bb:
        if g:guids.setdefault(name,set()).add(g)
    def mapone(seq):
        out={}
        for name,g,raw in seq:
            gs=guids.get(name,set())
            # A unique name bridges a legacy file with no GUID; distinct GUIDs stay distinct.
            key="guid:"+(g or next(iter(gs))) if g or len(gs)==1 else "name:"+name
            if key in out:raise Conflict(f"Nem egyértelmű vezérlőazonosító: {name}")
            out[key]=raw
        return out
    return pa,pb,mapone(aa),mapone(bb)

def keyboard_map(text):
    # OpenOMSI KeyboardCfg: [game]/[vehicles] followed by [entry], action,
    # scan code and modifier. Keep all bindings for the same action together.
    d={};section="game";seen=False
    lines=text.splitlines();i=0
    while i<len(lines):
        line=lines[i].strip();i+=1
        if not line or line.startswith(("#",";")):continue
        tag=line.casefold()
        if tag in ("[game]","[vehicles]"):section=tag[1:-1];seen=True;continue
        if tag!="[entry]" or i+2>=len(lines):return None
        action=lines[i].strip();code=lines[i+1].strip();modifier=lines[i+2].strip();i+=3
        if not action or action.startswith("[") or not re.fullmatch(r"-?\d+",code) or not re.fullmatch(r"-?\d+",modifier):return None
        d.setdefault(section+":"+action.casefold(),[]).append([action,code,modifier]);seen=True
    return d if seen else None

def keyboard_text(d):
    lines=[]
    for section in ("game","vehicles"):
        lines.append("["+section+"]")
        for key,bindings in d.items():
            if key.startswith(section+":"):
                for action,code,modifier in bindings:lines.extend(["","[entry]",action,code,modifier])
        lines.append("")
    return "\r\n".join(lines)+"\r\n"

def merge_config(a,b,base=None):
    """Return left bytes, right bytes and the common merge baseline."""
    left,enc_a=decode(a.read());right,enc_b=decode(b.read())
    newer_a=a.ns>=b.ns;enc=enc_a if newer_a else enc_b
    name=PurePosixPath(a.rel).name.casefold()
    if name=="settings.cfg":
        ma,mb=settings_map(left),settings_map(right)
        out=merge_map(ma,mb,base,a.ns,b.ns)
        # Preserve comments and original order from the newer file, retain unknown keys.
        template=left if newer_a else right;lines=[];seen=set()
        for line in template.splitlines():
            if line.strip() and not line.strip().startswith(("#",";")) and "=" in line:
                key=line.split("=",1)[0].strip().lower()
                if key in out:lines.append(f"{key}={out[key]}");seen.add(key)
            else:lines.append(line)
        lines.extend(f"{k}={v}" for k,v in out.items() if k not in seen)
        data=encode("\n".join(lines)+"\n",enc);return data,data,out
    if name=="gamectrler.cfg":
        pa,pb,ma,mb=controller_maps(left,right)
        out=merge_map(ma,mb,base,a.ns,b.ns)
        prefix=pa if newer_a else pb
        data=encode((prefix.strip()+"\n\n" if prefix.strip() else "")+
            "\r\n\r\n".join(v.replace("\n","\r\n") for v in out.values())+"\r\n",enc)
        return data,data,out
    if name=="keyboard.cfg":
        aa,bb=keyboard_map(left),keyboard_map(right)
        if aa is not None and bb is not None:
            out=merge_map(aa,bb,base,a.ns,b.ns)
            data=encode(keyboard_text(out),enc);return data,data,out
        # Unknown format: newest complete file, preserved by backup; no guessed parser.
        data=choose(a.read(),b.read(),None,a.ns,b.ns,name);return data,data,None
    if name=="profiles.json" or name=="graphics_profiles.json" or "graphics_profiles/" in a.rel.casefold():
        ma=json.loads(left);mb=json.loads(right)
        if not isinstance(ma,dict) or not isinstance(mb,dict):raise Conflict("Nem objektum alakú profil JSON")
        if name=="profiles.json":
            la=ma.pop("active",None);lb=mb.pop("active",None)
            out=merge_map(ma,mb,base,a.ns,b.ns)
            return (json.dumps({**out,"active":la},ensure_ascii=False,indent=2).encode(),
                    json.dumps({**out,"active":lb},ensure_ascii=False,indent=2).encode(),out)
        out=merge_map(ma,mb,base,a.ns,b.ns);data=json.dumps(out,ensure_ascii=False,indent=2).encode()
        return data,data,out
    if name=="seats.cfg":
        def parse(t):
            d={}
            for line in t.splitlines():
                if not line.strip():continue
                if "|" not in line:raise Conflict("Ismeretlen seats.cfg formátum")
                k=line.split("|",1)[0].casefold()
                if k in d:raise Conflict("Ismétlődő üléskulcs")
                d[k]=line
            return d
        out=merge_map(parse(left),parse(right),base,a.ns,b.ns)
        data=encode("\n".join(out.values())+"\n",enc);return data,data,out
    return None

@dataclass
class Op:
    root:Path; rel:str; side:str; expected:Entry|None
    source:Entry|None=None; data:bytes|None=None; ns:int=0; reason:str=""
    @property
    def size(self):return len(self.data) if self.data is not None else self.source.size
@dataclass
class Plan:
    ops:list[Op]=field(default_factory=list)
    conflicts:list[str]=field(default_factory=list)
    matched:int=0
    baseline:dict=field(default_factory=dict)
    state_key:str=""
    @property
    def total(self):return sum(x.size for x in self.ops)

def active_profile(entries):
    idx=entries.get("inputs/profiles.json")
    if not idx:return None
    try:
        name=json.loads(idx.read().decode("utf-8-sig")).get("active")
        if isinstance(name,str) and name and len(name)<=40 and len(valid_rel(name).parts)==1:return name
    except Exception:raise Conflict("Érvénytelen aktív profiljegyzék")
    return None

def projected(entries,name):
    out=dict(entries)
    if name:
        for f in ("keyboard.cfg","gamectrler.cfg"):
            live=entries.get("inputs/"+f);rel=f"Inputs/profiles/{name}/{f}";key=rel.casefold();old=out.get(key)
            if live and (not old or live.ns>old.ns):
                out[key]=Entry(live.path,rel,live.size,live.ns)
    return out

def plan_pair(a,b,kind,selected=(),direction="both",verify=True,prior=None,cancel=lambda:False,log=noop,write_sides=("A","B")):
    distinct(a,b)
    actual_a=scan(a,kind,selected,cancel,log);actual_b=scan(b,kind,selected,cancel,log)
    p=Plan();prior=prior or {};results={}
    blocked=set(actual_a.blocked)|set(actual_b.blocked)
    aliases=set(actual_a.aliases)|set(actual_b.aliases)
    for key in sorted(blocked):
        p.conflicts.append(f"{key}: eltérő tartalmú névütközés; A={actual_a.blocked.get(key,[])} B={actual_b.blocked.get(key,[])}")
    if kind=="profile" and (blocked or aliases):
        # A conflicting active profile can indirectly write other keys; block profile merge as a unit.
        p.conflicts.append("Profil névütközés: automatikus profil-összefésülés kihagyva.")
        return p
    active_a=active_profile(actual_a) if kind=="profile" else None
    active_b=active_profile(actual_b) if kind=="profile" else None
    if kind=="profile" and direction=="both":
        for mine,other,entries in ((active_a,active_b,actual_a),(active_b,active_a,actual_b)):
            if not mine and other and any(k in entries for k in ("inputs/keyboard.cfg","inputs/gamectrler.cfg")):
                raise Conflict("Az egyik oldalon névtelen aktív vezérlők vannak. Hozz létre egy OpenOMSI vezérlőprofilt ezen az oldalon, majd ismételd meg.")
        if not active_a and active_b and "inputs/profiles.json" not in actual_a:active_a=active_b
        if not active_b and active_a and "inputs/profiles.json" not in actual_b:active_b=active_a
    # In two-way profile sync, save live edits virtually to each named profile.
    aa=projected(actual_a,active_a) if direction=="both" else actual_a
    bb=projected(actual_b,active_b) if direction=="both" else actual_b
    live_keys={"inputs/keyboard.cfg","inputs/gamectrler.cfg"} if (active_a or active_b) and direction=="both" else set()
    def add(side,key,source=None,data=None,ns=0,reason=""):
        if side not in write_sides:return
        root,actual=(a,actual_a) if side=="A" else (b,actual_b)
        existing=actual.get(key);rel=existing.rel if existing else (source.rel if source else key)
        if data is not None:
            if existing and existing.size==len(data) and existing.read()==data:return
        elif existing and same(existing,source,cancel,verify):return
        p.ops.append(Op(root,rel,side,existing,source,data,ns,reason))
    for key in sorted(aa.keys()|bb.keys()):
        check(cancel)
        if key in live_keys or key in blocked:continue
        x,y=aa.get(key),bb.get(key)
        if key in aliases and x and y:
            if same(x,y,cancel,True):p.matched+=1
            else:p.conflicts.append(f"{key}: eltérő cél/forrás azonos tartalmú névaliasok mellett; nincs felülírás")
            continue
        try:
            if direction=="a2b":
                if x:add("B",key,x,ns=x.ns,reason="A → B");results[key]=(x,None,x.ns)
                continue
            if direction=="b2a":
                if y:add("A",key,y,ns=y.ns,reason="B → A");results[key]=(y,None,y.ns)
                continue
            if x and y and same(x,y,cancel,verify):
                src=x if x.ns>=y.ns else y;p.matched+=1
                add("A",key,src,ns=src.ns);add("B",key,src,ns=src.ns);results[key]=(src,None,src.ns)
                if key in prior:p.baseline[key]=prior[key]
                elif kind=="profile":
                    try:
                        cfg=merge_config(x,y)
                        if cfg is not None and cfg[2] is not None:p.baseline[key]=cfg[2]
                    except (Conflict,ValueError,TypeError,UnicodeError):pass
                continue
            if x and y and kind=="profile":
                merged=merge_config(x,y,prior.get(key))
                if merged is not None:
                    da,db,base=merged;ns=max(x.ns,y.ns)
                    add("A",key,x,da,ns,"Mező-/eszközszintű egyesítés")
                    add("B",key,y,db,ns,"Mező-/eszközszintű egyesítés")
                    if base is not None:p.baseline[key]=base
                    results[key]=(x,da,ns)
                    continue
            if x and y and x.ns==y.ns:raise Conflict("Azonos időbélyeg, különböző tartalom")
            src=x if y is None or (x and x.ns>y.ns) else y
            add("A",key,src,ns=src.ns,reason="Újabb/hiányzó fájl")
            add("B",key,src,ns=src.ns,reason="Újabb/hiányzó fájl")
            results[key]=(src,None,src.ns)
        except (Conflict,ValueError,UnicodeError,TypeError) as e:
            p.conflicts.append(f"{key}: {e}")
    # Reinstall each machine's own active profile; never switch its selected profile.
    for side,name,actual in (("A",active_a,actual_a),("B",active_b,actual_b)):
        if not name or not live_keys:continue
        for f in ("keyboard.cfg","gamectrler.cfg"):
            k=f"inputs/profiles/{name}/{f}".casefold()
            if k not in results:continue
            src,data,ns=results[k];live="inputs/"+f
            # Explicit rel rather than named source path.
            if live not in actual:
                target=Entry(src.path,live,src.size,src.ns)
            else:target=src
            add(side,live,target,data,ns,"A helyi aktív profil frissítése")
    return p

def write_op(op,backup,job,cancel=lambda:False,progress=noop):
    check(cancel);dest=safe(op.root,op.rel)
    if op.expected:
        if not dest.is_file() or stamp(dest)!=(op.expected.size,op.expected.ns):raise Conflict(f"Cél időközben változott: {dest}")
    elif dest.exists():raise Conflict(f"Új fájl jelent meg: {dest}")
    if op.source and op.data is None and stamp(op.source.path)!=(op.source.size,op.source.ns):raise Conflict(f"Forrás időközben változott: {op.source.path}")
    dest.parent.mkdir(parents=True,exist_ok=True)
    fd,tmp=tempfile.mkstemp(prefix=".omsisync-",dir=dest.parent);tmp=Path(tmp)
    try:
        h=hashlib.sha256()
        with os.fdopen(fd,"wb") as out:
            if op.data is not None:
                check(cancel);out.write(op.data);h.update(op.data);progress(len(op.data))
            else:
                with op.source.path.open("rb") as f:
                    while block:=f.read(CHUNK):
                        check(cancel);out.write(block);h.update(block);progress(len(block))
            out.flush();os.fsync(out.fileno())
        if op.source and op.data is None and stamp(op.source.path)!=(op.source.size,op.source.ns):raise Conflict("A forrás megváltozott másolás közben")
        if sha(tmp,cancel)!=h.hexdigest():raise IOError("Visszaellenőrzési hiba")
        if op.expected:
            if stamp(dest)!=(op.expected.size,op.expected.ns):raise Conflict("A cél megváltozott")
            bak=safe(backup,job+"/"+op.side+"/"+op.rel);bak.parent.mkdir(parents=True,exist_ok=True)
            shutil.copy2(dest,bak)
            if sha(bak,cancel)!=sha(dest,cancel):raise IOError("Biztonsági mentés ellenőrzése sikertelen")
        elif dest.exists():raise Conflict("A cél közben megjelent")
        check(cancel);os.utime(tmp,ns=(op.ns,op.ns));os.replace(tmp,dest)
    finally:tmp.unlink(missing_ok=True)

def execute(plan,backup,job,cancel=lambda:False,log=noop,progress=noop):
    done=0;errors=[]
    for op in plan.ops:
        check(cancel)
        try:write_op(op,backup,job,cancel,progress);done+=1;log(f"OK {op.side} · {op.rel}")
        except Cancelled:raise
        except Exception as e:errors.append(f"{op.rel}: {e}");log("HIBA "+errors[-1])
    return done,errors

