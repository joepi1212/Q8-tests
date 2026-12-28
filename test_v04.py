import unittest
from groups import aggregate_state, make_group
from q8_core import demo_snapshot, backup_payload
import test_v03

class TestGlobal(unittest.TestCase):
    def test_native_only(self):
        s=demo_snapshot(); g=make_group('wall','pairs',[1,2],s); l=make_group('crop','layers',[{'layer':1,'main':102,'backup':103}],s)
        self.assertEqual(aggregate_state(s,[l]),'EMPTY')
        self.assertEqual(aggregate_state(s,[g,l]),'MAIN')
        s['backup']=backup_payload(s['backup'],[1,2],'BACKUP')
        self.assertEqual(aggregate_state(s,[g,l]),'BACKUP')
        self.assertEqual(aggregate_state(s,[g],False),'OFFLINE')

class TestFeedback(unittest.TestCase):
    def test_status(self):
        fixture=test_v03.RemoteTests();fixture.setUp()
        try:
            fixture.b.publish({'online':True,'ready':True,'remote_enabled':True,'global_state':'MIXED','groups':[{'id':'abc','name':'Wall','state':'BACKUP'}]})
            self.assertEqual(fixture.req('/api/v1/groups/abc/status')[1]['state'],'BACKUP')
            self.assertEqual(fixture.req('/api/v1/groups/all/status')[1]['state'],'MIXED')
            self.assertEqual(fixture.req('/api/v1/groups/missing/status')[0],404)
            self.assertEqual(fixture.req('/api/v1/groups/abc/status',auth=False)[0],401)
        finally:fixture.tearDown()
# Avoid unittest discovering the imported test fixture a second time.
