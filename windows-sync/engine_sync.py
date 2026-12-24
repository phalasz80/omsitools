"""Lossless, causal, offline-first synchronisation of supported engine settings.

Only explicitly reversible mappings are shared. Hardware/graphics stay local by
default. Immutable content-addressed events require no cross-device clock or lock.
"""
from __future__ import annotations
import copy, hashlib, json, math, os, re, tempfile, tomllib, uuid, contextlib, subprocess
from dataclasses import dataclass
from pathlib import Path
from sync_core import public_root, distinct, safe, Cancelled, Conflict, check

@dataclass(frozen=True)
class Field:
    section:str
    target:str
    typ:type
    local:bool=False
    scale:int=1
    choices:tuple=()
    minimum:float|None=None
    maximum:float|None=None

FIELDS={}
def add(section, names, typ, local=False, scale=1, choices=(), minimum=None, maximum=None):
    if isinstance(names,str): names={x:x for x in names.split()}
    for o,n in names.items():FIELDS[o]=Field(section,n,typ,local,scale,choices,minimum,maximum)

add('ui','chat name_tags navigator show_fps tooltips',bool)
add('ui','language',str,choices=('ENG','DEU','FRA','CES','RUS','NLD','POL','HUN','ESP','ITA','POR','CHN','JPN'))
add('ui','units',str,choices=('metric','uk','us'))
add('ui','navigator_corner',str,choices=('bottom-left','bottom-right','top-left','top-right'))
add('ui',{'ui_opacity':'opacity'},float,minimum=0,maximum=1)
add('ui',{'ui_scale':'scale'},float,True,minimum=.5,maximum=3)
add('ui',{'ui_scale_window':'scale_window'},bool,True)
add('gameplay','collision_objects collision_vehicles collision_pedestrians driver exact_fare hands_in_cab auto_clutch auto_shift momentary_gears time_sync metar_sync',bool)
add('gameplay',{'rear_door_boarding':'pax_rear_entry'},bool)
add('gameplay','boarding',str,choices=('auto','manual'))
add('gameplay','metar_station',str)
add('gameplay','maintenance',int,minimum=0,maximum=10)
add('gameplay','time_speed',float,minimum=0,maximum=30)
add('passengers',{'pax_density':'density'},float,minimum=0,maximum=3)
add('passengers',{'ai_max_humans':'max_humans'},int,minimum=50,maximum=1000)
add('passengers',{'passenger_hailing':'hail_buses'},bool)
add('passengers',{'pax_voices':'voices'},str,choices=('all','off','own'))
add('ai',{'ai_unsched_factor':'unsched_factor'},float,scale=100,minimum=.25,maximum=2)
add('ai',{'ai_max_parked':'max_parked'},int,choices=(35,100,250))
add('navigator',{'nav_ai':'ai','nav_arrows':'arrows'},bool)
add('camera','alt_view head_movement steer_look',bool)
add('camera',{'camera_collision':'collision','driverview_smooth':'smooth'},bool)
add('camera','fov look_sens seat_x seat_y seat_z steer_look_angle steer_look_response',float,True)
add('camera',{'seat_pitch_deg':'head_pitch'},float,True)
add('audio',{'volume':'master-volume','vol_ai':'ai-volume','vol_scenery':'scenery-volume'},float,True,minimum=0,maximum=1)
add('audio','doppler',bool,True)
add('graphics','anisotropy',int,True,choices=(1,2,4,8,16))
add('graphics','msaa',int,True,choices=(1,2,4,8))
add('graphics','shadows ssao shadow_blobs lamp_shadows detail_textures texture_compression clouds vsync',bool,True)
add('graphics','shadow_size',int,True,choices=(512,1024,2048,4096))
add('graphics','mirror_size',int,True,choices=(0,128,256,512,1024))
add('graphics','cloud_quality',str,True,choices=('low','medium','high'))
add('graphics','mirror_refresh',str,True,choices=('eco','full','frozen'))
add('graphics','view_distance max_obj_dist',float,True,minimum=100,maximum=10000)
add('graphics','min_obj_size',float,True,minimum=0,maximum=1)
add('graphics','render_scale',float,True,minimum=.25,maximum=1)
add('graphics','max_fps',int,True,minimum=15,maximum=240)
add('graphics','led_glow',int,True,minimum=0,maximum=20)
add('graphics','led_mips',float,True,minimum=0,maximum=10)
add('graphics','nightmap_glow',int,True,minimum=0,maximum=20)
# Non-reversible, hardware IDs, paths, plugin permissions, controller/keyboard,
# graphics presets, update channels and telemetry deliberately not included.
MAX_FILE=8*1024*1024
MAX_EVENTS=50000
ID=re.compile(r'^[a-f0-9]{64}$')
SLUG=re.compile(r'^[a-zA-Z0-9_-]{1,48}$')

def canonical(x):
    return json.dumps(x,ensure_ascii=False,sort_keys=True,separators=(',',':'),allow_nan=False).encode('utf-8')
def digest(x):return hashlib.sha256(x).hexdigest()
def valid_value(key,v):
    f=FIELDS[key]
    if f.typ is float:
        if type(v) not in (int,float) or not math.isfinite(v):raise ValueError(key)
        v=round(float(v),6)
    elif type(v) is not f.typ:raise ValueError(key)
    if f.choices and v not in f.choices:raise ValueError(key)
    if f.minimum is not None and v<f.minimum:raise ValueError(key)
    if f.maximum is not None and v>f.maximum:raise ValueError(key)
    if key=='metar_station' and v and not re.fullmatch(r'[A-Z]{4}',v):raise ValueError(key)
    return v

def read_bytes(p):
    p=public_root(p)
    if not p.is_file():raise ValueError(f'Konfiguráció nem található: {p}')
    if p.stat().st_size>MAX_FILE:raise ValueError(f'Túl nagy konfiguráció: {p}')
    return p.read_bytes()
def read_open(raw):
    t=raw.decode('utf-8-sig'); values={};seen=set()
    for line in t.splitlines():
        if not line.strip() or line.lstrip().startswith(('#',';')):continue
        if '=' not in line:raise ValueError('Ismeretlen OpenOMSI konfigurációs sor')
        k,v=line.split('=',1);k=k.strip()
        if k in seen:raise ValueError('Duplikált OpenOMSI kulcs: '+k)
        seen.add(k)
        if k not in FIELDS:continue
        f=FIELDS[k];v=v.strip()
        try:
            if f.typ is bool:
                if v not in ('0','1'):raise ValueError()
                v=v=='1'
            elif f.typ is float:v=float(v)/f.scale
            else:v=f.typ(v)
            values[k]=valid_value(k,v)
        except (ValueError,TypeError):pass # unsupported value remains untouched
    return values
def read_neo(raw):
    p=tomllib.loads(raw.decode('utf-8-sig'));values={}
    for k,f in FIELDS.items():
        try:values[k]=valid_value(k,p[f.section][f.target])
        except (KeyError,ValueError,TypeError):pass
    return values
def patch(raw,engine,updates):
    if not updates:return raw
    newline='\r\n' if b'\r\n' in raw else '\n'
    bom=raw.startswith(b'\xef\xbb\xbf');text=raw.decode('utf-8-sig');lines=text.splitlines(keepends=True)
    locs={};section=''
    for i,line in enumerate(lines):
        if engine=='neo' and re.match(r'^\s*\[',line):
            section=line.strip().strip('[]')
        m=re.match(r'^([ \t]*)([\w-]+)([ \t]*=[ \t]*)(.*?)(\r?\n)?$',line)
        if not m:continue
        for key in updates:
            f=FIELDS[key]
            if (engine=='open' and m[2]==key) or (engine=='neo' and section==f.section and m[2]==f.target):
                if key in locs:raise Conflict('Ismétlődő kulcs: '+key)
                locs[key]=(i,m)
    if set(locs)!=set(updates):raise Conflict('Nem létező célkulcs; nincs automatikus hozzáadás')
    for key,v in updates.items():
        f=FIELDS[key];v=valid_value(key,v);i,m=locs[key]
        if engine=='open':
            if type(v) is bool:out=str(int(v))
            elif f.scale!=1:out=format(v*f.scale,'.8g')
            else:out=str(v)
        else:out=json.dumps(v,ensure_ascii=False)
        # Preserve whitespace/comment suffix for TOML scalar values.
        tail=''
        old=m[4]
        if engine=='neo':
            cm=re.match(r'^(?:"(?:[^"\\]|\\.)*"|\S+)([ \t]+#.*)$',old)
            if cm:tail=cm[1]
        lines[i]=m[1]+m[2]+m[3]+out+tail+(m[5] or '')
    result=('\ufeff' if bom else '')+''.join(lines);result=result.encode('utf-8')
    reader=read_open if engine=='open' else read_neo
    if any(reader(result).get(k)!=valid_value(k,v) for k,v in updates.items()):raise Conflict('Konverziós ellenőrzés sikertelen')
    if engine=='neo':
        before=tomllib.loads(text);after=tomllib.loads(result.decode('utf-8-sig'))
        for k,v in updates.items():
            f=FIELDS[k];before[f.section][f.target]=after[f.section][f.target]
        if before!=after:raise Conflict('Nem engedélyezett konfigurációváltozás')
    return result

def atomic(path,data):
    path=public_root(path);path.parent.mkdir(parents=True,exist_ok=True)
    fd,tmp=tempfile.mkstemp(prefix='.omsisync-',dir=path.parent)
    try:
        with os.fdopen(fd,'wb') as f:f.write(data);f.flush();os.fsync(f.fileno())
        os.replace(tmp,path)
    finally:
        if os.path.exists(tmp):os.unlink(tmp)
def immutable(path,data):
    # Identical ID means identical content. No cloud object is ever overwritten.
    if path.exists():
        if read_bytes(path)!=data:raise Conflict('Meglévő esemény eltér: '+path.name)
        return
    path.parent.mkdir(parents=True,exist_ok=True)
    # Unique temp files; another publisher of the same content is harmless.
    atomic(path,data)
def event(events,key,value,parents):
    value=valid_value(key,value)
    body={'schema':1,'key':key,'value':value,'parents':sorted(set(parents))}
    ident=digest(canonical(body));events[ident]=body;return ident
def validate(events,local=None):
    if len(events)>MAX_EVENTS:raise ValueError('Túl sok esemény')
    for i,b in events.items():
        if not ID.fullmatch(i) or not isinstance(b,dict) or set(b)!={'schema','key','value','parents'} or b['schema']!=1 or digest(canonical(b))!=i:raise ValueError('Érvénytelen esemény')
        key=b['key']
        if key not in FIELDS or (local is not None and FIELDS[key].local!=local):raise ValueError('Nem engedélyezett szinkronmező')
        if type(b['parents']) is not list or b['parents']!=sorted(set(b['parents'])) or valid_value(key,b['value'])!=b['value']:raise ValueError('Hibás eseményérték')
        for p in b['parents']:
            if p not in events:raise Conflict('Hiányos Drive előzmény; várd meg a letöltést')
            if events[p]['key']!=key:raise ValueError('Eltérő kulcsú szülő')
    # A content-addressed cycle would require a hash fixed point; also reject explicitly.
    done=set();visiting=set()
    def visit(i):
        if i in done:return
        if i in visiting:raise ValueError('Ciklikus előzmény')
        visiting.add(i)
        for p in events[i]['parents']:visit(p)
        visiting.remove(i);done.add(i)
    for i in events:visit(i)
def heads(events):
    parents={p for b in events.values() for p in b['parents']};out={}
    for i,b in events.items():
        if i not in parents:out.setdefault(b['key'],[]).append(i)
    return {k:sorted(v) for k,v in out.items()}
def load_state(path):
    if not path.exists():return {'schema':1,'events':{},'seen':{}}
    s=json.loads(read_bytes(path))
    if s.get('schema')!=1 or not isinstance(s.get('events'),dict) or not isinstance(s.get('seen'),dict):raise ValueError('Sérült helyi szinkronállapot')
    validate(s['events']);return s
def load_cloud(cloud,group):
    if cloud is None:return {}
    root=public_root(cloud)
    if not root.is_dir():raise ValueError('A Drive mappa nem elérhető; válassz offline módot')
    d=safe(root,'OMSI-EngineSync-v1/'+group+'/events')
    if not d.exists():return {}
    out={}
    for p in d.iterdir():
        if p.suffix!='.json':continue
        if not ID.fullmatch(p.stem):raise Conflict('Ismeretlen Drive esemény: '+p.name)
        out[p.stem]=json.loads(read_bytes(p))
        if len(out)>MAX_EVENTS:raise ValueError('Túl sok esemény')
    # Missing parents may already exist in local cache; validate after union.
    for i,b in out.items():
        if digest(canonical(b))!=i or not isinstance(b,dict) or b.get('key') not in FIELDS or FIELDS[b['key']].local:raise ValueError('Érvénytelen Drive esemény')
    return out

@dataclass
class Preview:
    state_path:Path
    state_raw:bytes|None
    state:dict
    paths:dict
    raw:dict
    values:dict
    updates:dict
    conflicts:dict
    heads:dict
    cloud:Path|None
    group:str
    include_local:bool

def preview(paths,state_dir,group='default',cloud=None,include_local=False,cancel=lambda:False):
    if not SLUG.fullmatch(group):raise ValueError('Profilazonosító: 1–48 betű, szám, kötőjel vagy aláhúzás')
    if not paths or set(paths)-{'open','neo'}:raise ValueError('Legalább egy motor szükséges')
    paths={k:public_root(v) for k,v in paths.items()}
    if len(set(paths.values()))!=len(paths):raise ValueError('Azonos konfigurációs fájl')
    state_dir=public_root(state_dir)
    for p in paths.values():distinct(p.parent,state_dir)
    if cloud is not None:
        cloud=public_root(cloud)
        distinct(state_dir,cloud)
        for p in paths.values():distinct(p.parent,cloud)
    state_path=state_dir/('engine-'+group+'.json');state_raw=read_bytes(state_path) if state_path.exists() else None
    state=load_state(state_path);events=state['events'];events.update(load_cloud(cloud,group));validate(events)
    raw={k:read_bytes(p) for k,p in paths.items()}
    values={k:(read_open(v) if k=='open' else read_neo(v)) for k,v in raw.items()}
    # A local scope event never goes to cloud; all local scopes share this machine's state only.
    for engine,vals in values.items():
        check(cancel);rep=engine+':'+str(paths[engine]);seen=state['seen'].setdefault(rep,{})
        for key,value in vals.items():
            if FIELDS[key].local and not include_local:continue
            last=seen.get(key)
            if last:
                ident=last['id']
                if ident not in events or events[ident]['key']!=key or events[ident]['value']!=last['value']:raise Conflict('Sérült helyi előzmény: '+key)
                if value==last['value']:continue
                parents=[ident]
            else:parents=[]
            ident=event(events,key,value,parents)
            seen[key]={'id':ident,'value':value}
    h=heads(events);updates={k:{} for k in paths};conflicts={}
    for key,ids in h.items():
        if FIELDS[key].local and not include_local:continue
        if not any(key in v for v in values.values()):continue
        by={canonical(events[i]['value']):events[i]['value'] for i in ids}
        if len(by)>1:
            conflicts[key]=[events[i]['value'] for i in ids];continue
        val=next(iter(by.values()))
        ident=event(events,key,val,ids) if len(ids)>1 else ids[0];h[key]=[ident]
        for engine,vals in values.items():
            if key in vals and vals[key]!=val:updates[engine][key]=val
    return Preview(state_path,state_raw,state,paths,raw,values,updates,conflicts,h,cloud,group,include_local)

def resolve(p,key,value):
    if key not in p.conflicts:raise ValueError('Nincs ilyen konfliktus')
    value=valid_value(key,value)
    if value not in p.conflicts[key]:raise ValueError('Csak létező konfliktusváltozat választható')
    ident=event(p.state['events'],key,value,p.heads[key]);p.heads[key]=[ident];del p.conflicts[key]
    for engine,vals in p.values.items():
        if key in vals and vals[key]!=value:p.updates[engine][key]=value
        else:p.updates[engine].pop(key,None)

@contextlib.contextmanager
def local_lock(p):
    p=public_root(p);p.parent.mkdir(parents=True,exist_ok=True)
    with p.open('a+b') as f:
        f.seek(0,2)
        if f.tell()==0:f.write(b'0');f.flush()
        f.seek(0)
        if os.name=='nt':
            import msvcrt
            try:msvcrt.locking(f.fileno(),msvcrt.LK_NBLCK,1)
            except OSError as e:raise Conflict('Másik helyi szinkronizálás fut') from e
        else:
            import fcntl
            try:fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)
            except OSError as e:raise Conflict('Másik helyi szinkronizálás fut') from e
        try:yield
        finally:
            f.seek(0)
            if os.name=='nt':msvcrt.locking(f.fileno(),msvcrt.LK_UNLCK,1)
            else:fcntl.flock(f,fcntl.LOCK_UN)
def ensure_closed():
    if os.name!='nt':return
    import csv
    proc=subprocess.run(['tasklist','/FO','CSV','/NH'],capture_output=True,check=True,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
    for row in csv.reader(proc.stdout.decode('utf-8',errors='replace').splitlines()):
        if row and row[0].lower() in {'openomsi.exe','openomsi-launcher.exe','openomsi_launcher.exe','neoomsi.exe','neoomsi-launcher.exe','neoomsi_launcher.exe','omsi.exe'}:
            raise Conflict('Zárd be a futó játékot/launchert: '+row[0])
def apply(p,backup,cancel=lambda:False):
    with local_lock(p.state_path.parent/'engine-sync.lock'):
        ensure_closed()
        return _apply(p,backup,cancel)
def _apply(p,backup,cancel):
    check(cancel)
    # Reject stale preview, including new cloud history before local mutation.
    if (read_bytes(p.state_path) if p.state_path.exists() else None)!=p.state_raw:raise Conflict('A helyi előzmény megváltozott; új előnézet kell')
    for engine,path in p.paths.items():
        if read_bytes(path)!=p.raw[engine]:raise Conflict('A játék konfigurációja megváltozott; új előnézet kell')
    events=p.state['events'];validate(events)
    if p.cloud is not None:
        remote=load_cloud(p.cloud,p.group)
        if set(remote)-set(events):raise Conflict('Új Drive esemény jelent meg; új előnézet kell')
    output={e:patch(p.raw[e],e,p.updates[e]) for e in p.paths}
    backup=public_root(backup)/('engine-'+uuid.uuid4().hex)
    for e,path in p.paths.items():
        if output[e]!=p.raw[e]:atomic(backup/(e+'-'+path.name),p.raw[e])
    # Persist all causal events first; each endpoint's baseline updates only after its write.
    # An interruption after a write but before baseline ends as an equal-value branch, never data loss.
    p.state_path.parent.mkdir(parents=True,exist_ok=True)
    atomic(p.state_path,canonical(p.state))
    for engine,path in p.paths.items():
        check(cancel)
        if read_bytes(path)!=p.raw[engine]:raise Conflict('A játék konfigurációja időközben változott')
        if output[engine]!=p.raw[engine]:atomic(path,output[engine])
        vals=(read_open(output[engine]) if engine=='open' else read_neo(output[engine]))
        seen=p.state['seen'][engine+':'+str(path)]
        for key,ids in p.heads.items():
            if key in p.conflicts or key not in vals or (FIELDS[key].local and not p.include_local):continue
            ident=ids[0]
            if vals[key]==events[ident]['value']:seen[key]={'id':ident,'value':vals[key]}
        atomic(p.state_path,canonical(p.state))
    count=0
    if p.cloud is not None:
        d=safe(p.cloud,'OMSI-EngineSync-v1/'+p.group+'/events')
        for i,b in sorted(events.items()):
            check(cancel)
            if FIELDS[b['key']].local:continue
            immutable(d/(i+'.json'),canonical(b));count+=1
    return {'changed':sum(len(v) for v in p.updates.values()),'conflicts':len(p.conflicts),'cloud_events':count,'backup':str(backup)}
