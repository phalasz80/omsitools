"""Portable, private cloud snapshots. ZIP or a native 7z envelope, Drive folder/rclone."""
from __future__ import annotations
import hashlib,json,os,re,shutil,socket,subprocess,tempfile,time,uuid,zipfile
from datetime import datetime,timezone
from pathlib import Path
from sync_core import CHUNK, allowed, check, scan, safe, stamp, sha, Cancelled, noop, valid_rel

NAME=re.compile(r"^OMSI-Sync-[A-Za-z0-9_-]+-\d{8}T\d{12}Z-[a-f0-9]{8}\.(?:zip|7z)$")
MAX_CONFIG=32*1024*1024
def archive_name(ext,device=None):
    device=re.sub(r"[^A-Za-z0-9_-]","_",device or socket.gethostname())[:60] or "PC"
    return f"OMSI-Sync-{device}-{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')}-{uuid.uuid4().hex[:8]}.{ext}"
def find_exe(tool):
    exe=shutil.which(tool)
    if exe:return exe
    if tool=="7z":
        for env in ("ProgramFiles","ProgramFiles(x86)"):
            p=Path(os.environ.get(env,"C:/Program Files"))/"7-Zip"/"7z.exe"
            if p.is_file():return str(p)
    raise RuntimeError(f"{tool} nem található. Telepítsd és add a PATH-hoz.")
def command(argv,cancel=lambda:False,log=noop,capture=False,cwd=None):
    # No shell and no credentials in arguments or log. A temp file avoids pipe deadlocks.
    with tempfile.TemporaryFile() as output:
        p=subprocess.Popen(argv,stdout=output,stderr=subprocess.STDOUT,cwd=cwd,
                           creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
        try:
            while p.poll() is None:check(cancel);time.sleep(.15)
        except Cancelled:
            p.terminate()
            try:p.wait(5)
            except subprocess.TimeoutExpired:p.kill();p.wait()
            raise
        output.seek(0);s=output.read().decode("utf-8",errors="replace")
        if p.returncode:raise RuntimeError(f"Külső programhiba ({p.returncode}): {s[-1200:]}")
        if capture:return s
        log(s[-400:].strip() or "Külső művelet sikeres")
def build_zip(path,roots,selected,compression=zipfile.ZIP_DEFLATED,cancel=lambda:False,log=noop,progress=noop):
    manifest={"schema":1,"created":datetime.now(timezone.utc).isoformat(),"device":socket.gethostname(),"files":[]}
    with zipfile.ZipFile(path,"w",compression=compression,allowZip64=True,compresslevel=5 if compression==zipfile.ZIP_DEFLATED else None) as z:
        for kind,root in roots.items():
            entries=scan(root,kind,selected if kind=="content" else (),cancel,log)
            if entries.blocked:raise ValueError("Eltérő névütközés: hiányos snapshot nem menthető.")
            for e in entries.values():
                check(cancel);path_in=kind+"/"+e.rel;h=hashlib.sha256()
                info=zipfile.ZipInfo(path_in);info.compress_type=compression
                # Use manifest nanoseconds, not ZIP's coarse DOS timestamp.
                with e.path.open("rb") as f,z.open(info,"w",force_zip64=True) as out:
                    while block:=f.read(CHUNK):check(cancel);out.write(block);h.update(block);progress(len(block))
                if stamp(e.path)!=(e.size,e.ns):raise IOError(f"A forrás megváltozott: {e.path}")
                manifest["files"].append({"path":path_in,"bytes":e.size,"mtime_ns":e.ns,"sha256":h.hexdigest()})
        z.writestr("manifest.json",json.dumps(manifest,ensure_ascii=False,indent=2))
    if not manifest["files"]:raise ValueError("Nincs kiválasztott menthető fájl")
    return manifest

def build_archive(path,roots,selected,cancel=lambda:False,log=noop,progress=noop):
    if path.suffix==".7z":
        exe=find_exe("7z")
        with tempfile.TemporaryDirectory() as td:
            payload=Path(td)/"payload.zip"
            build_zip(payload,roots,selected,zipfile.ZIP_STORED,cancel,log,progress)
            log("7-Zip tömörítés…")
            command([exe,"a","-t7z","-mx=3","-mmt=2",str(path),"payload.zip"],cancel,log,cwd=td)
            command([exe,"t",str(path)],cancel,log)
    else:build_zip(path,roots,selected,zipfile.ZIP_DEFLATED,cancel,log,progress)
    return path

def unpack_zip(path,target,cancel=lambda:False,log=noop,progress=noop):
    with zipfile.ZipFile(path) as z:
        infos=z.infolist()
        # Validate all members before writing anything, including case collisions.
        names={}
        for i in infos:
            valid_rel(i.filename)
            key=i.filename.casefold()
            if key in names or i.is_dir() or (i.external_attr>>16)&0o170000==0o120000:
                raise ValueError(f"Tiltott vagy ismételt ZIP-bejegyzés: {i.filename}")
            names[key]=i
        mi=names.get("manifest.json")
        if not mi or mi.file_size>MAX_CONFIG:raise ValueError("Hiányos/túl nagy manifest")
        manifest=json.loads(z.read(mi))
        if manifest.get("schema")!=1 or not isinstance(manifest.get("files"),list):raise ValueError("Ismeretlen archívum")
        expected={}
        for r in manifest["files"]:
            p=r["path"];valid_rel(p);kind,rel=p.split("/",1)
            if kind not in {"content","profile"} or not allowed(rel,kind):raise ValueError("Nem engedélyezett fájl: "+p)
            k=p.casefold()
            if k in expected or k not in names or names[k].filename!=p:raise ValueError("Érvénytelen manifest")
            if type(r["bytes"]) is not int or r["bytes"]<0 or names[k].file_size!=r["bytes"] or not re.fullmatch(r"[a-f0-9]{64}",r["sha256"]):raise ValueError("Hibás fájlméret/hash")
            if type(r["mtime_ns"]) is not int or not 0<=r["mtime_ns"]<2**63:raise ValueError("Érvénytelen időbélyeg")
            expected[k]=r
        if set(names)!={"manifest.json"}|set(expected):raise ValueError("Manifesten kívüli fájl")
        if sum(r["bytes"] for r in expected.values())>shutil.disk_usage(target).free:raise IOError("Nincs elegendő szabad hely")
        for r in expected.values():
            check(cancel);dest=safe(target,r["path"]);dest.parent.mkdir(parents=True,exist_ok=True);h=hashlib.sha256();n=0
            with z.open(r["path"]) as f,dest.open("xb") as o:
                while block:=f.read(CHUNK):
                    check(cancel);n+=len(block)
                    if n>r["bytes"]:raise IOError("Méreteltérés")
                    o.write(block);h.update(block);progress(len(block))
            if n!=r["bytes"] or h.hexdigest()!=r["sha256"]:raise IOError("SHA-256 ellenőrzés sikertelen")
            os.utime(dest,ns=(r["mtime_ns"],r["mtime_ns"]))
    log(f"Archívum ellenőrizve · {len(expected)} fájl")
    return manifest

def unpack_archive(path,target,cancel=lambda:False,log=noop,progress=noop):
    if path.suffix==".7z":
        exe=find_exe("7z")
        with tempfile.TemporaryDirectory() as td:
            # Envelope permitted to contain exactly one regular payload.zip, not a path or link.
            listing=command([exe,"l","-slt",str(path)],cancel,log,True)
            listing=listing.replace("\r\n","\n")
            if "----------\n" not in listing:raise ValueError("Érvénytelen 7z lista")
            entries=listing.split("----------\n",1)[1]
            paths=re.findall(r"(?m)^Path = (.+)$",entries)
            if paths!=["payload.zip"] or re.search(r"(?mi)^(?:Symbolic Link|Hard Link|Folder) = (?!-\s*$).+",entries):raise ValueError("Nem OMSI Sync 7z boríték")
            size=re.search(r"(?m)^Size = (\d+)$",entries)
            if not size or int(size.group(1))>shutil.disk_usage(td).free:raise IOError("Nincs hely a 7z kibontásához")
            # stream the one named member to a file instead of allowing archive paths to write files
            payload=Path(td)/"payload.zip"
            with payload.open("wb") as out,tempfile.TemporaryFile() as err:
                p=subprocess.Popen([exe,"x","-so",str(path),"payload.zip"],stdout=out,stderr=err,
                                   creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
                try:
                    while p.poll() is None:check(cancel);time.sleep(.15)
                except Cancelled:p.kill();p.wait();raise
                if p.returncode:raise IOError("7z kibontás sikertelen")
            if payload.stat().st_size!=int(size.group(1)):raise IOError("7z méreteltérés")
            return unpack_zip(payload,target,cancel,log,progress)
    return unpack_zip(path,target,cancel,log,progress)

class Drive:
    """A Drive for desktop folder or a pre-configured rclone Google Drive remote."""
    def __init__(self,value,mode="folder",cancel=lambda:False,log=noop):
        self.value=value.strip();self.mode=mode;self.cancel=cancel;self.log=log
        if not self.value:raise ValueError("Adj meg Drive mappát")
        if mode=="folder":
            self.folder=Path(value).expanduser().resolve()
            if not self.folder.is_dir():raise ValueError("A Drive mappa nem elérhető")
        else:
            if not re.fullmatch(r"[A-Za-z0-9_-]+:[^\r\n]*",self.value):raise ValueError("rclone távoli útvonal: remote:mappa")
            self.exe=find_exe("rclone")
    def list(self):
        if self.mode=="folder":names=[p.name for p in self.folder.iterdir() if p.is_file()]
        else:names=command([self.exe,"lsf","--files-only",self.value],self.cancel,self.log,True).splitlines()
        return sorted((n for n in names if NAME.fullmatch(n)),key=lambda n:n.rsplit("-",2)[-2],reverse=True)
    def remote(self,name):
        if not NAME.fullmatch(name):raise ValueError("Érvénytelen snapshot név")
        return self.value.rstrip("/")+"/"+name if not self.value.endswith(":") else self.value+name
    def get(self,name,dest):
        if not NAME.fullmatch(name):raise ValueError("Érvénytelen fájlnév")
        if self.mode=="folder":
            with (self.folder/name).open("rb") as f,dest.open("wb") as o:
                while b:=f.read(CHUNK):check(self.cancel);o.write(b)
        else:command([self.exe,"copyto",self.remote(name),str(dest),"--checksum"],self.cancel,self.log)
        return dest
    def put(self,path):
        if not NAME.fullmatch(path.name):raise ValueError("Érvénytelen snapshot név")
        if self.mode=="folder":
            dest=self.folder/path.name;tmp=self.folder/("."+path.name+".part")
            if dest.exists() or tmp.exists():raise FileExistsError(dest)
            try:
                with path.open("rb") as f,tmp.open("xb") as o:
                    while b:=f.read(CHUNK):check(self.cancel);o.write(b)
                if sha(tmp,self.cancel)!=sha(path,self.cancel):raise IOError("Drive helyi visszaolvasási hiba")
                os.replace(tmp,dest)
            finally:tmp.unlink(missing_ok=True)
            self.log("Drive kliensmappa: helyi SHA-256 egyezik; az internetes feltöltés állapotát a Drive kliens jelzi.")
        else:
            command([self.exe,"copyto",str(path),self.remote(path.name),"--immutable","--checksum"],self.cancel,self.log)
            remote=json.loads(command([self.exe,"lsjson","--stat","--hash",self.remote(path.name)],self.cancel,self.log,True))
            h=hashlib.md5(usedforsecurity=False)
            with path.open("rb") as f:
                while b:=f.read(CHUNK):check(self.cancel);h.update(b)
            if remote.get("Size")!=path.stat().st_size or remote.get("Hashes",{}).get("MD5","").lower()!=h.hexdigest():
                raise IOError("Távoli Drive méret/MD5 nem igazolt")
            self.log("Online Google Drive: méret és MD5 visszaellenőrizve.")

