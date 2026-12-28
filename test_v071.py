import copy,json,tempfile,unittest,urllib.request,urllib.error
from pathlib import Path
from test_v066 import MockFrame
import physical_mvr as pm
from remote import Bridge
from q8_core import BASE

class Frame(MockFrame):
    def __init__(self):
        super().__init__(); self.data['layers']=json.loads(Path('mvr-engine/fixture.json').read_text());self.set_physical_arm(True);self.mvr_writes=[]
    def request(self,url,method='GET',body=None,auth=False,discovery=False):
        if method=='PUT' and '/layers/' in url:
            self.mvr_writes.append((url,copy.deepcopy(body))); attr=url.rsplit('/',1)[1]
            for row in body:
                l=next(l for l in self.data['layers'] if l['layerId']==row['layerId'])
                if attr=='source':l['source']['general'].update(row['source']['general'])
                elif attr=='aspect-ratio':l['aspectRatio'].update({k:row[k] for k in ('aspectRatio','locked')})
                else:k='UMD' if attr=='umd' else attr;l[k]=copy.deepcopy(row[k])
            return {'code':0}
        return super().request(url,method,body,auth,discovery)

class PhysicalMVR(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.root=Path(self.tmp.name);self.d=Frame();self.q={'screen':4096,'project':'Test','name':'Look','action':'capture'};pm.operate(self.d,self.root,self.q);self.p=pm.load(self.root)['presets'][0];self.q.update(action='recall',id=self.p['id'])
    def change(self):pm.target_layers(self.d.data,4096)[0]['window']['x']+=1
    def test_recall_and_undo_leave_other_bank_and_backup_unchanged(self):
        self.change();before=copy.deepcopy(self.d.data);self.assertEqual(pm.operate(self.d,self.root,self.q)['backup'],before['backup']);self.assertEqual(pm.target_layers(self.d.data,4097),pm.target_layers(before,4097));self.assertEqual(pm.target_layers(self.d.data,4096),self.p['layers']);self.assertEqual(len(self.d.mvr_writes),1);pm.operate(self.d,self.root,dict(self.q,action='undo'));self.assertEqual(self.d.data,before)
    def test_disarmed_rejected(self):
        self.d.set_physical_arm(False);self.change()
        with self.assertRaises(ValueError):pm.operate(self.d,self.root,self.q)
        self.assertFalse(self.d.mvr_writes)
    def test_reboot_rejected(self):
        self.d.boot='new';self.change()
        with self.assertRaises(ValueError):pm.operate(self.d,self.root,self.q)
        self.assertFalse(self.d.mvr_writes)
    def test_cross_bank_rejected(self):
        with self.assertRaises(ValueError):pm.operate(self.d,self.root,dict(self.q,screen=4097))
        self.assertFalse(self.d.mvr_writes)
    def test_changed_window_id_rejected(self):
        pm.target_layers(self.d.data,4096)[0]['layerId']+=1000
        with self.assertRaises(ValueError):pm.operate(self.d,self.root,self.q)
        self.assertFalse(self.d.mvr_writes)
    def test_changed_catalog_rejected(self):
        self.d.data['interfaces'][0]['general']['name']='changed'
        with self.assertRaises(ValueError):pm.operate(self.d,self.root,self.q)
        self.assertFalse(self.d.mvr_writes)
    def test_other_bank_change_stops_before_write(self):
        self.change();before=self.d.snapshot();pm.target_layers(self.d.data,4097)[0]['window']['x']+=1
        with self.assertRaises(ValueError):pm.apply(self.d,4096,self.p['layers'],before)
        self.assertFalse(self.d.mvr_writes)
    def test_project_isolation(self):
        with self.assertRaises(ValueError):pm.operate(self.d,self.root,dict(self.q,project='Other'))
        self.assertFalse(self.d.mvr_writes)
    def test_http_job(self):
        b=Bridge(0,'test');b.start();self.addCleanup(b.stop);b.publish({'mvr_presets':[{'id':self.p['id']}],'mvr_context':'bank','context':'frame:1','ready':True,'remote_enabled':True});req=urllib.request.Request(f'http://127.0.0.1:{b.port}/api/v1/mvr/{self.p["id"]}/recall',method='POST',headers={'Authorization':'Bearer test'});r=json.load(urllib.request.urlopen(req));self.assertEqual(b.queue.get_nowait(),(r['job'],'mvr:'+self.p['id'],'bank','frame:1'))
