import copy, json, tempfile, unittest, urllib.request, urllib.error
from pathlib import Path
from groups import *
from remote import Bridge
from q8_core import demo_snapshot

class GroupsTests(unittest.TestCase):
    def setUp(self):self.s=demo_snapshot()
    def test_persist_and_token(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'groups.json'; c=load(p); g=make_group('Wall','pairs',[1,2,3],self.s); profile(c,'virtual1')['groups'].append(g); save(p,c); self.assertEqual(load(p),c); self.assertEqual(profile(c,'virtual2')['groups'],[]); self.assertEqual(persistent_token(p.with_name('token')),persistent_token(p.with_name('token')))
    def test_state_and_dedup(self):
        g=make_group('Wall','pairs',[1,2],self.s); h=make_group('Other','pairs',[2,3],self.s); self.assertEqual(combined([g,h],self.s),('pairs',[1,2,3])); self.s['backup']=backup_payload(self.s['backup'],[1],'BACKUP'); self.assertEqual(group_state(self.s,g),'MIXED'); self.s['backup']=backup_payload(self.s['backup'],[2],'BACKUP'); self.assertEqual(group_state(self.s,g),'BACKUP')
    def test_stale(self):
        g=make_group('Wall','pairs',[1],self.s); self.s['backup']['sourceBackup']['backup'][0]['backupSourceId']=999; self.assertEqual(group_state(self.s,g),'STALE'); self.assertRaises(ValueError,combined,[g],self.s)
    def test_modes_and_conflicts(self):
        g=make_group('Wall','pairs',[1],self.s); h=make_group('Layer','layers',[{'layer':1,'main':102,'backup':103}],self.s); j=make_group('Conflict','layers',[{'layer':1,'main':102,'backup':105}],self.s); self.assertRaises(ValueError,combined,[g,h],self.s); self.assertRaises(ValueError,combined,[h,j],self.s)
    def test_crop_group_identity(self):
        g=make_group('Layer','layers',[{'layer':1,'main':102,'backup':103}],self.s); self.assertEqual(group_state(self.s,g),'MAIN'); self.s['crops'][0]['crop']['xRatio']=.1; self.assertEqual(group_state(self.s,g),'STALE')
class RemoteTests(unittest.TestCase):
    def setUp(self):
        self.b=Bridge(0); self.b.start(); self.base='http://127.0.0.1:'+str(self.b.port); self.b.publish({'context':'demo:1','ready':True,'remote_enabled':True,'groups':[{'id':'abc','state':'MAIN'}]})
    def tearDown(self):self.b.stop()
    def req(self,path,method='GET',auth=True):
        h={'Authorization':'Bearer '+self.b.token} if auth else {}; r=urllib.request.Request(self.base+path,headers=h,method=method)
        try:
            with urllib.request.urlopen(r,timeout=3) as f:return f.status,json.load(f)
        except urllib.error.HTTPError as e:return e.code,json.load(e)
    def test_auth_and_job(self):
        self.assertEqual(self.req('/api/v1/status',auth=False)[0],401); self.assertEqual(self.req('/api/v1/groups/abc/main','POST',False)[0],401); self.assertEqual(self.req('/api/v1/status')[1]['groups'][0]['state'],'MAIN'); code,body=self.req('/api/v1/groups/abc/backup','POST'); self.assertEqual(code,202); job,g,t,c=self.b.queue.get_nowait(); self.assertEqual((job,g,t,c),(body['job'],'abc','BACKUP','demo:1')); self.b.complete(job,'confirmed'); self.assertEqual(self.req('/api/v1/jobs/'+job)[1]['state'],'confirmed')
    def test_disarmed_unknown(self):
        self.assertEqual(self.req('/api/v1/groups/wrong/main','POST')[0],404); self.b.publish({'ready':False,'remote_enabled':True,'groups':[]}); self.assertEqual(self.req('/api/v1/groups/all/main','POST')[0],409)
if __name__=='__main__':unittest.main()
