import os,sys,runpy,traceback
from pathlib import Path
from datetime import datetime
root=Path(__file__).resolve().parent
os.environ['TCL_LIBRARY']=str(root/'tcl'/'tcl8.6')
os.environ['TK_LIBRARY']=str(root/'tcl'/'tk8.6')
sys.dont_write_bytecode=True
sys.path.insert(0,str(root))
home=Path(os.environ['LOCALAPPDATA'])/'OMSITools'/'Sync'
home.mkdir(parents=True,exist_ok=True)
try:
    from engine_sync import local_lock
    with local_lock(home/'application.lock'):
        runpy.run_path(str(root/'app.py'),run_name='__main__')
except Exception as e:
    with (home/'launch.log').open('a',encoding='utf-8') as f:f.write(str(datetime.now())+'\n'+traceback.format_exc()+'\n')
    import ctypes
    ctypes.windll.user32.MessageBoxW(None,str(e)+'\nNapló: '+str(home/'launch.log'),'OMSI Sync 0.3.1',16)
