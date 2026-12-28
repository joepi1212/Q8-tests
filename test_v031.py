import copy, unittest
from q8_core import *
from groups import make_group, combined, group_state

class FakeDevice(Device):
    def __init__(self,snap):
        super().__init__(); self.sn='virtual-test'; self.auth='test'; self.snap=copy.deepcopy(snap); self.puts=[]
    def snapshot(self): return copy.deepcopy(self.snap)
    def api(self,path,method='GET',body=None,auth=True):
        self.puts.append((path,method,copy.deepcopy(body)))
        assert path==LAYER_SOURCE and method=='PUT'
        for p in body:
            l=next(l for l in self.snap['layers'] if l['layerId']==p['layerId'])
            l['source']=copy.deepcopy(p['source'])
        return {'code':0}

class MappingRegression(unittest.TestCase):
    def setUp(self):
        self.s=demo_snapshot(); self.m=[{'layer':1,'main':102,'backup':103},{'layer':2,'main':104,'backup':105}]
    def test_initialize_unknown_group(self):
        self.s['layers'][0]['source']['general']={'sourceId':10,'sourceType':2}
        g=make_group('Wall','layers',self.m,self.s)
        self.assertEqual(group_state(self.s,g),'UNKNOWN')
        mode,selection=combined([g],self.s)
        d=FakeDevice(self.s); fresh,_=d.switch(mode,selection,'BACKUP',self.s)
        self.assertEqual(group_state(fresh,g),'BACKUP'); self.assertEqual(len(d.puts),1)
        self.assertEqual(fresh['layers'][0]['window'],self.s['layers'][0]['window'])
    def test_unrelated_changes(self):
        d=FakeDevice(self.s); d.snap['interfaces'][0]['state']=3; d.snap['layers'][0]['selected']=1; d.snap['layers'][5]['general']['name']='Unrelated'
        fresh,_=d.switch('layers',self.m,'BACKUP',self.s)
        self.assertEqual(len(d.puts),1); self.assertEqual(active_layer(fresh['layers'][0],fresh['crops']),103)
    def test_relevant_change_rejected(self):
        d=FakeDevice(self.s); d.snap['layers'][0]['window']['x']=99
        with self.assertRaisesRegex(ValueError,'Selected layer'):d.switch('layers',self.m,'BACKUP',self.s)
        self.assertFalse(d.puts)
    def test_crop_change_rejected(self):
        d=FakeDevice(self.s); d.snap['crops'][0]['crop']['xRatio']=0.2
        with self.assertRaises(ValueError):d.switch('layers',self.m,'BACKUP',self.s)
        self.assertFalse(d.puts)
    def test_distinct_crop_ratios(self):
        self.s['crops'][1]['crop']['widthRatio']=0.5
        p=layer_payload(self.s['layers'],self.s['crops'],self.s['interfaces'],self.m,'BACKUP')
        self.assertEqual(p[0]['source']['general']['sourceId'],103);self.assertNotIn('window',p[0])
    def test_readback_formats(self):
        l=self.s['layers'][0]; l['source']['general']={'sourceId':'102','sourceType':'8'}
        self.assertEqual(active_layer(l,self.s['crops']),102)
        l['source']['general']={'sourceName':self.s['crops'][0]['name']}
        self.assertEqual(active_layer(l,self.s['crops']),102)
        l['source']['general']['sourceType']=2; l['source']['general']['sourceId']=102
        self.assertIsNone(active_layer(l,self.s['crops']))
    def test_missing_crop_rejected(self):
        self.s['crops'].pop(0)
        with self.assertRaises(ValueError):layer_payload(self.s['layers'],self.s['crops'],self.s['interfaces'],self.m,'MAIN')
    def test_duplicate_ids_rejected(self):
        self.s['layers'].append(copy.deepcopy(self.s['layers'][0]))
        with self.assertRaises(ValueError):layer_payload(self.s['layers'],self.s['crops'],self.s['interfaces'],self.m,'MAIN')
