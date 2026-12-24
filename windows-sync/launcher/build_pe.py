"""Build the small x64 GUI launcher with GNU as/objcopy (no Go toolchain needed).
The first 4 KiB is RX; imports and buffers in a separate RW/NX section.
"""
from pathlib import Path
import struct, subprocess,tempfile,sys
ROOT=Path(__file__).resolve().parent
def align(n,a):return (n+a-1)//a*a
with tempfile.TemporaryDirectory() as td:
    obj=Path(td)/'launch.o';raw=Path(td)/'launch.bin'
    subprocess.run(['as','--64',str(ROOT/'winlaunch.S'),'-o',str(obj)],check=True)
    symbols={}
    for l in subprocess.check_output(['nm','-n',str(obj)],text=True).splitlines():
        bits=l.split()
        if len(bits)==3:symbols[bits[2]]=int(bits[0],16)
    reloc=subprocess.check_output(['objdump','-r',str(obj)],text=True)
    if 'RELOCATION RECORDS' in reloc:raise RuntimeError('Unexpected relocation')
    subprocess.run(['objcopy','-O','binary','--only-section=.text',str(obj),str(raw)],check=True)
    data=raw.read_bytes()
offset=symbols['data_start'];assert offset==4096
code=data[:offset];rw=data[offset:]
def u16(b,o,v):struct.pack_into('<H',b,o,v)
def u32(b,o,v):struct.pack_into('<I',b,o,v)
def u64(b,o,v):struct.pack_into('<Q',b,o,v)
head=bytearray(512);head[:2]=b'MZ';u32(head,0x3c,0x80)
p=0x80;head[p:p+4]=b'PE\0\0';p+=4
struct.pack_into('<HHIIIHH',head,p,0x8664,2,0,0,0,240,0x22);p+=20
u16(head,p,0x20b);head[p+2]=1
u32(head,p+4,align(len(code),512));u32(head,p+8,align(len(rw),512))
u32(head,p+16,4096+symbols['start']);u32(head,p+20,4096);u64(head,p+24,0x140000000)
u32(head,p+32,4096);u32(head,p+36,512)
u16(head,p+40,6);u16(head,p+48,6)
u32(head,p+56,align(4096+len(data),4096));u32(head,p+60,512)
u16(head,p+68,2);u16(head,p+70,0x100)
u64(head,p+72,1024*1024);u64(head,p+80,4096);u64(head,p+88,1024*1024);u64(head,p+96,4096)
u32(head,p+108,16)
for index,begin,end in [(1,'import_start','import_end'),(12,'iat_start','iat_end')]:
    u32(head,p+112+index*8,4096+symbols[begin]);u32(head,p+116+index*8,symbols[end]-symbols[begin])
p+=240
for name,buf,va,fo,flags in [(b'.text',code,4096,512,0x60000020),(b'.data',rw,8192,512+align(len(code),512),0xc0000040)]:
    struct.pack_into('<8sIIIIIIHHI',head,p,name,len(buf),va,align(len(buf),512),fo,0,0,0,0,flags);p+=40
assert p<=512
out=Path(sys.argv[1]) if len(sys.argv)>1 else ROOT.parent/'OMSIToolsSync.exe'
out.write_bytes(head+code.ljust(align(len(code),512),b'\0')+rw.ljust(align(len(rw),512),b'\0'))
print(out,out.stat().st_size)
