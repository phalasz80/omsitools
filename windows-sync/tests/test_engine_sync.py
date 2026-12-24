import tempfile,unittest, json
from pathlib import Path
from engine_sync import preview,apply,resolve,read_open,read_neo,Conflict,patch
class EngineTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.root=Path(self.temp.name);self.cloud=self.root/'drive';self.cloud.mkdir()
    def tearDown(self):self.temp.cleanup()
    def pc(self,name,lang='ENG',n=100,gpu=4):
        root=self.root/name;root.mkdir();o=root/'open';o.mkdir();npath=root/'neo';npath.mkdir()
        a=o/'settings.cfg';b=npath/'settings.toml'
        a.write_text(f'# comment\nlanguage={lang}\nai_max_humans={n}\nanisotropy={gpu}\nunknown_path=E:/OMSI\n')
        b.write_text(f'[ui]\nlanguage = "{lang}" # comment\n[passengers]\nmax_humans = {n}\n[graphics]\nanisotropy = {gpu}\n[controller]\ndevices = ["LOCAL"]\n')
        return {'open':a,'neo':b},root/'state',root/'backups'
    def p(self,pc,cloud=True,local=False):return preview(pc[0],pc[1],'Test',self.cloud if cloud else None,local)
    def a(self,pc,p):return apply(p,pc[2])
    def test_initial_conflict_and_local(self):
        pc=self.pc('a');pc[0]['neo'].write_text(pc[0]['neo'].read_text().replace('ENG','DEU'))
        p=self.p(pc,False);self.assertIn('language',p.conflicts);resolve(p,'language','DEU');self.a(pc,p)
        self.assertIn('language=DEU',pc[0]['open'].read_text());self.assertNotIn('language',self.p(pc,False).conflicts)
        self.assertIn('unknown_path=E:/OMSI',pc[0]['open'].read_text());self.assertIn('devices = ["LOCAL"]',pc[0]['neo'].read_text())
    def test_asynchronous_cloud_different_keys(self):
        a,b=self.pc('a',gpu=4),self.pc('b',gpu=16)
        self.a(a,self.p(a,True,True));self.a(b,self.p(b,True,True))
        a[0]['open'].write_text(a[0]['open'].read_text().replace('ENG','DEU'))
        b[0]['neo'].write_text(b[0]['neo'].read_text().replace('max_humans = 100','max_humans = 400'))
        self.a(a,self.p(a,False));self.a(b,self.p(b,False))
        self.a(a,self.p(a));self.a(b,self.p(b));p=self.p(a)
        self.assertFalse(p.conflicts);self.a(a,p)
        for pc in (a,b):
            self.assertEqual(read_open(pc[0]['open'].read_bytes())['language'],'DEU')
            self.assertEqual(read_neo(pc[0]['neo'].read_bytes())['ai_max_humans'],400)
        self.assertEqual(read_open(a[0]['open'].read_bytes())['anisotropy'],4);self.assertEqual(read_open(b[0]['open'].read_bytes())['anisotropy'],16)
        self.assertFalse(any(json.loads(f.read_text())['key']=='anisotropy' for f in self.cloud.rglob('*.json')))
    def test_divergence_and_resolution(self):
        a,b=self.pc('a'),self.pc('b')
        for pc in (a,b):self.a(pc,self.p(pc))
        for pc,num in ((a,200),(b,400)):
            pc[0]['open'].write_text(pc[0]['open'].read_text().replace('ai_max_humans=100',f'ai_max_humans={num}'))
            self.a(pc,self.p(pc,False))
        self.a(a,self.p(a));p=self.p(b);self.assertIn('ai_max_humans',p.conflicts)
        self.a(b,p);p=self.p(a);self.assertIn('ai_max_humans',p.conflicts)
        resolve(p,'ai_max_humans',400);self.a(a,p);self.a(b,self.p(b))
        self.assertFalse(self.p(a).conflicts);self.assertEqual(read_open(a[0]['open'].read_bytes())['ai_max_humans'],400)
    def test_stale_preview(self):
        a=self.pc('a');p=self.p(a);a[0]['neo'].write_text(a[0]['neo'].read_text()+'\n# another edit\n')
        with self.assertRaises(Conflict):self.a(a,p)
    def test_backup(self):
        a=self.pc('a');a[0]['open'].write_text(a[0]['open'].read_text().replace('ENG','DEU'))
        p=self.p(a);resolve(p,'language','DEU');before=a[0]['neo'].read_bytes();result=self.a(a,p)
        self.assertEqual((Path(result['backup'])/'neo-settings.toml').read_bytes(),before)
    def test_unknown_values_not_written(self):
        a=self.pc('a');a[0]['neo'].write_text(a[0]['neo'].read_text().replace('anisotropy = 4','anisotropy = 99'))
        p=self.p(a,False,True);self.assertNotIn('anisotropy',p.updates['neo'])
    def test_remote_incomplete_rejected(self):
        a,b=self.pc('a'),self.pc('b');self.a(a,self.p(a))
        a[0]['open'].write_text(a[0]['open'].read_text().replace('ENG','DEU'));self.a(a,self.p(a))
        events=list(self.cloud.rglob('*.json'))
        for e in events:
            j=json.loads(e.read_text())
            if j['key']=='language' and not j['parents']:e.unlink()
        with self.assertRaises(Conflict):self.p(b)
    def test_patch_preserves_comment_and_crlf(self):
        b=b'[ui]\r\nlanguage = "ENG" # keep\r\n[controller]\r\ndevices = ["x"]\r\n'
        self.assertEqual(patch(b,'neo',{'language':'DEU'}),b.replace(b'ENG',b'DEU'))
if __name__=='__main__':unittest.main()
