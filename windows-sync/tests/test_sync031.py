import tempfile,unittest,json
from pathlib import Path
from engine_sync import preview,apply,resolve,read_neo,read_open,patch,Conflict
class Sync031(unittest.TestCase):
    def setUp(self):
        self.t=tempfile.TemporaryDirectory();self.root=Path(self.t.name);self.cloud=self.root/'drive';self.cloud.mkdir()
    def tearDown(self):self.t.cleanup()
    def cfg(self,name,language='ENG',sens=.5,flag=8):
        r=self.root/name;r.mkdir();a=r/'open';a.mkdir();b=r/'neo';b.mkdir()
        o=a/'settings.cfg';n=b/'settings.toml'
        o.write_text(f'language={language}\nmetar_station=EDDB\nmetar_sync=1\npad_steer_smooth=200\npad_steer_speed=2.5\npad_deadzone=0.05\npad_steer_linear=0\n')
        n.write_text(f'[ui]\nlanguage = "{language}"\n[gameplay]\nmetar_station = "EDDB"\nmetar_sync = true\n[start_menu]\nicao = "EDDB"\nmetar_live = true\nweather = "metar-sync:"\ncustom_weather = ""\n[controls]\nstick_sens = {sens}\nsteer_center = true\n[controller]\ndeadzone = 0.05\n[controller."Xbox"]\naxis0 = 0\naxis0_flags = {flag}\naxis4 = 4\naxis4_flags = 20\nButton0 = "x"\nsecond = "LOCAL"\n[controller."HID"]\naxis0 = 0\naxis0_flags = 0\n')
        return {'open':o,'neo':n},r/'state',r/'backup'
    def test_selected_only_and_future_reenable(self):
        a,b=self.cfg('a','ENG'),self.cfg('b','DEU')
        for c in (a,b):apply(preview(c[0],c[1],'T',self.cloud,categories={'weather_settings'}),c[2])
        self.assertIn('language = "DEU"',b[0]['neo'].read_text())
        self.assertFalse(any(json.loads(p.read_text())['key']=='language' for p in self.cloud.rglob('*.json')))
        p=preview(a[0],a[1],'T',self.cloud,categories={'ui'});apply(p,a[2])
        p=preview(b[0],b[1],'T',self.cloud,categories={'ui'});self.assertIn('language',p.conflicts)
    def test_device_opt_in_and_matching(self):
        a,b=self.cfg('a'),self.cfg('b',flag=0)
        key='neo_device/Xbox'
        for c in (a,b):apply(preview(c[0],c[1],'T',self.cloud,categories={'devices'},device_names={'Xbox'}),c[2])
        p=preview(b[0],b[1],'T',self.cloud,categories={'devices'},device_names={'Xbox'})
        self.assertIn(key,p.conflicts);good=read_neo(a[0]['neo'].read_bytes())[key];resolve(p,key,good);apply(p,b[2])
        self.assertEqual(read_neo(b[0]['neo'].read_bytes())[key]['axis0_flags'],8)
        text=b[0]['neo'].read_text();self.assertIn('second = "LOCAL"',text);self.assertIn('[controller."HID"]\naxis0 = 0\naxis0_flags = 0',text)
        self.assertFalse(any(json.loads(f.read_text())['key']=='neo_device/HID' for f in self.cloud.rglob('*.json')))
    def test_controller_not_selected(self):
        a,b=self.cfg('a'),self.cfg('b',flag=0)
        for c in (a,b):apply(preview(c[0],c[1],'T',self.cloud,categories={'ui'}),c[2])
        self.assertEqual(read_neo(b[0]['neo'].read_bytes())['neo_device/Xbox']['axis0_flags'],0)
    def test_weather_async_nonoverlap_and_conflict(self):
        a=self.root/'A';b=self.root/'B';a.mkdir();b.mkdir();(a/'Clear.owt').write_text('clear');(b/'Fog.owt').write_text('fog')
        pa={'weather_a':a};pb={'weather_a':b}
        def go(paths,state,backup,cloud=True):
            p=preview(paths,self.root/state,'W',self.cloud if cloud else None,categories={'weather_files'})
            apply(p,self.root/backup);return p
        go(pa,'sa','ba');go(pb,'sb','bb');go(pa,'sa','ba')
        self.assertEqual((a/'fog.owt').read_text(),'fog');self.assertEqual((b/'clear.owt').read_text(),'clear')
        (a/'Clear.owt').write_text('light');(b/'clear.owt').write_text('heavy')
        go(pa,'sa','ba',False);go(pb,'sb','bb',False);go(pa,'sa','ba')
        p=preview(pb,self.root/'sb','W',self.cloud,categories={'weather_files'});self.assertIn('weather/clear.owt',p.conflicts)
        resolve(p,'weather/clear.owt',p.values['weather_a']['weather/clear.owt']);apply(p,self.root/'bb')
        go(pa,'sa','ba');self.assertEqual((a/'Clear.owt').read_text(),'heavy');self.assertFalse((a/'clear.owt').exists())
        self.assertFalse(preview(pa,self.root/'sa','W',self.cloud,categories={'weather_files'}).conflicts)
    def test_weather_local_missing_no_delete(self):
        a=self.root/'a';b=self.root/'b';a.mkdir();b.mkdir();(a/'Rain.owt').write_text('rain')
        paths={'weather_a':a,'weather_b':b}
        p=preview(paths,self.root/'s','W',categories={'weather_files'});apply(p,self.root/'bak')
        self.assertEqual((b/'rain.owt').read_text(),'rain')
        (b/'rain.owt').unlink();p=preview(paths,self.root/'s','W',categories={'weather_files'});apply(p,self.root/'bak');self.assertTrue((b/'rain.owt').exists())
    def test_weather_stale(self):
        a=self.root/'a';b=self.root/'b';a.mkdir();b.mkdir();(a/'Rain.owt').write_text('rain')
        p=preview({'weather_a':a,'weather_b':b},self.root/'s','W',categories={'weather_files'})
        (a/'Rain.owt').write_text('new')
        with self.assertRaises(Conflict):apply(p,self.root/'bak')
if __name__=='__main__':unittest.main()
