import os, tempfile, time, unittest, zipfile, json
from pathlib import Path
from sync_core import *
from cloud import *

class SyncTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.root=Path(self.temp.name)
        self.a=self.root/"a";self.b=self.root/"b";self.bak=self.root/"backup";self.a.mkdir();self.b.mkdir()
    def tearDown(self):self.temp.cleanup()
    def put(self,root,rel,txt,ts=1000000000):
        p=root/rel;p.parent.mkdir(parents=True,exist_ok=True)
        p.write_bytes(txt if isinstance(txt,bytes) else txt.encode());os.utime(p,ns=(ts,ts));return p
    def plan(self,kind="content",**kw):return plan_pair(self.a,self.b,kind,**kw)
    def apply(self,p):
        n,e=execute(p,self.bak,"job");self.assertFalse(e,e);return n
    def test_bidirection_backup_and_missing(self):
        self.put(self.a,"maps/test/a.map","new",3*10**9);self.put(self.b,"Maps/test/a.map","old",10**9)
        self.put(self.b,"Weather/only.cfg","b",2*10**9)
        p=self.plan();self.assertEqual(len(p.ops),2);self.apply(p)
        self.assertEqual((self.b/"Maps/test/a.map").read_text(),"new")
        self.assertEqual((self.a/"Weather/only.cfg").read_text(),"b")
        self.assertEqual((self.bak/"job/B/Maps/test/a.map").read_text(),"old")
        self.assertEqual(len(self.plan().ops),0)
    def test_equal_timestamp_conflict_and_no_deletion(self):
        self.put(self.a,"Maps/a","1");self.put(self.b,"Maps/a","2")
        p=self.plan();self.assertEqual(len(p.conflicts),1);self.assertEqual(len(p.ops),0)
    def test_one_way_and_filter(self):
        self.put(self.a,"Vehicles/A/a.bus","new");self.put(self.a,"Maps/x","no")
        self.put(self.b,"Vehicles/A/a.bus","later",5*10**9)
        p=self.plan(selected=["Vehicles/A"],direction="a2b");self.apply(p)
        self.assertEqual((self.b/"Vehicles/A/a.bus").read_text(),"new");self.assertFalse((self.b/"Maps/x").exists())
    def test_settings_three_way(self):
        self.put(self.a,"settings.cfg","x=1\ny=2\n");self.put(self.b,"settings.cfg","x=1\ny=2\n")
        baseline=self.plan("profile").baseline
        self.put(self.a,"settings.cfg","x=3\ny=2\nnewA=yes\n",2*10**9)
        self.put(self.b,"settings.cfg","x=1\ny=4\nnewB=yes\n",3*10**9)
        p=self.plan("profile",prior=baseline);self.apply(p)
        for root in (self.a,self.b):
            self.assertEqual(settings_map((root/"settings.cfg").read_text()),{"x":"3","y":"4","newa":"yes","newb":"yes"})
    def test_controller_union_newer(self):
        def ctrl(n,g,v):return f"[ctrl]\n{n}\n0\n[openOMSI.GUID]\n{g}\n[openOMSI.FFInvert]\n{v}\n"
        self.put(self.a,"Inputs/gamectrler.cfg",ctrl("Wheel","ABC",0)+ctrl("Pedals","DEF",0),1000000000)
        self.put(self.b,"Inputs/gamectrler.cfg",ctrl("Wheel","ABC",1)+ctrl("Box","XYZ",0),2000000000)
        p=self.plan("profile");self.apply(p)
        for r in (self.a,self.b):
            _,dev=device_blocks((r/"Inputs/gamectrler.cfg").read_text())
            self.assertEqual(len(dev),3)
            self.assertTrue(any(g=="abc" and "[openOMSI.FFInvert]\n1" in raw for _,g,raw in dev))
    def test_keyboard_native_entries(self):
        def k(a,b):return "[game]\n[entry]\nfoo\n"+str(a)+"\n0\n[vehicles]\n[entry]\nbar\n"+str(b)+"\n1\n"
        self.put(self.a,"Inputs/keyboard.cfg",k(10,20))
        self.put(self.b,"Inputs/keyboard.cfg",k(10,20))
        baseline=self.plan("profile").baseline
        self.put(self.a,"Inputs/keyboard.cfg",k(11,20),2*10**9)
        self.put(self.b,"Inputs/keyboard.cfg",k(10,21),3*10**9)
        p=self.plan("profile",prior=baseline);self.apply(p)
        d=keyboard_map((self.a/"Inputs/keyboard.cfg").read_text())
        self.assertEqual(d["game:foo"][0][1],"11")
        self.assertEqual(d["vehicles:bar"][0][1],"21")
    def test_active_profile_independent(self):
        for root,name,ts in ((self.a,"Wheel",2*10**9),(self.b,"Pad",3*10**9)):
            self.put(root,"Inputs/profiles.json",json.dumps({"active":name,"default":name,"buses":{name:name}}),ts)
            self.put(root,"Inputs/keyboard.cfg",name,ts)
            self.put(root,f"Inputs/profiles/{name}/keyboard.cfg",name+"old",10**9)
        p=self.plan("profile");self.assertFalse(p.conflicts,p.conflicts);self.apply(p)
        for r,n in ((self.a,"Wheel"),(self.b,"Pad")):
            self.assertEqual(json.loads((r/"Inputs/profiles.json").read_text())["active"],n)
            self.assertEqual((r/"Inputs/keyboard.cfg").read_text(),n)
            self.assertEqual((r/"Inputs/profiles/Wheel/keyboard.cfg").read_text(),"Wheel")
            self.assertEqual((r/"Inputs/profiles/Pad/keyboard.cfg").read_text(),"Pad")
    def test_stale_plan_refuses(self):
        self.put(self.a,"Maps/a","new",2*10**9);self.put(self.b,"Maps/a","old")
        p=self.plan();self.put(self.b,"Maps/a","edited",3*10**9)
        n,e=execute(p,self.bak,"job");self.assertEqual(n,0);self.assertTrue(e);self.assertEqual((self.b/"Maps/a").read_text(),"edited")
    def test_archive_roundtrip(self):
        self.put(self.a,"Maps/A/a.map",b"data",1234567800)
        self.put(self.a,"Maps/B/b.map",b"not included")
        self.put(self.b,"settings.cfg","x=1")
        name=archive_name("zip","TEST");self.assertTrue(NAME.fullmatch(name))
        zip=self.root/name;build_archive(zip,{"content":self.a,"profile":self.b},["Maps/A"])
        dst=self.root/"out";dst.mkdir()
        unpack_archive(zip,dst)
        self.assertEqual((dst/"content/Maps/A/a.map").read_bytes(),b"data")
        self.assertEqual((dst/"content/Maps/A/a.map").stat().st_mtime_ns,1234567800)
        self.assertFalse((dst/"content/Maps/B").exists())
        self.assertEqual((dst/"profile/settings.cfg").read_text(),"x=1")
        drive=self.root/"drive";drive.mkdir();d=Drive(str(drive));d.put(zip);self.assertEqual(d.list(),[name])
        self.assertEqual(sha(drive/name),sha(zip))
    def test_7z_roundtrip(self):
        try:find_exe("7z")
        except RuntimeError:self.skipTest("7-Zip nincs telepítve")
        self.put(self.a,"Maps/Example/a","teszt")
        path=self.root/archive_name("7z","TEST")
        build_archive(path,{"content":self.a},["Maps"])
        dst=self.root/"out";dst.mkdir();unpack_archive(path,dst)
        self.assertEqual((dst/"content/Maps/Example/a").read_text(),"teszt")
    def test_cloud_restore_merges_without_writing_remote(self):
        self.put(self.a,"settings.cfg","x=1\nlocal=yes\n",2*10**9)
        self.put(self.b,"settings.cfg","x=2\nremote=yes\n",3*10**9)
        p=self.plan("profile",write_sides=("A",));self.assertEqual(len(p.ops),1)
        self.apply(p)
        self.assertEqual(settings_map((self.a/"settings.cfg").read_text()),{"x":"2","local":"yes","remote":"yes"})
        self.assertNotIn("local=",(self.b/"settings.cfg").read_text())
    def test_bad_zip_and_paths(self):
        f=self.root/"bad.zip"
        with zipfile.ZipFile(f,"w") as z:z.writestr("../evil","oops")
        dst=self.root/"out";dst.mkdir()
        with self.assertRaises(ValueError):unpack_archive(f,dst)
        for p in ("C:/a","foo/../x","x/COM1.txt","x/a:b","x/a.","a\\b"):
            with self.assertRaises(ValueError):valid_rel(p)
    def test_cancel(self):
        self.put(self.a,"Maps/a","new")
        with self.assertRaises(Cancelled):self.plan(cancel=lambda:True)
    def test_same_root_rejected(self):
        with self.assertRaises(ValueError):plan_pair(self.a,self.a,"content")
    def test_shared_baseline_preserves_controller_edits(self):
        text="[ctrl]\nWheel\n0\n[openOMSI.GUID]\nabc\n"
        self.put(self.a,"Inputs/gamectrler.cfg",text);self.put(self.b,"Inputs/gamectrler.cfg",text)
        p=self.plan("profile");self.assertIn("inputs/gamectrler.cfg",p.baseline)
    def test_sessions_and_profile_whitelist(self):
        self.put(self.a,"sessions/test.json","{}");self.put(self.a,"tokens.json","private");self.put(self.a,"game.log","private")
        p=self.plan("profile");self.assertEqual(len(p.ops),1);self.apply(p)
        self.assertTrue((self.b/"sessions/test.json").exists());self.assertFalse((self.b/"tokens.json").exists())
if __name__=="__main__":unittest.main()
