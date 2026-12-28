import unittest,copy
from q8_core import *
class CoreTest(unittest.TestCase):
 def test_group(self):
  s=demo_snapshot(); before=copy.deepcopy(s['backup']); out=backup_payload(s['backup'],[1,2,3],'BACKUP'); self.assertEqual([state(r) for r in out['sourceBackup']['backup']],['BACKUP']*3+['MAIN']*3); self.assertEqual(s['backup'],before); self.assertEqual(out['sourceBackup']['backup'][3:],before['sourceBackup']['backup'][3:])
 def test_manual_guard(self):
  s=demo_snapshot(); s['backup']['sourceBackup']['backup'][0]['switchMode']=0
  with self.assertRaises(ValueError):backup_payload(s['backup'],[1],'BACKUP')
 def test_layer_batch(self):
  s=demo_snapshot(); p=layer_payload(s['layers'],s['crops'],s['interfaces'],[{'layer':1,'main':102,'backup':103},{'layer':2,'main':104,'backup':105}],'BACKUP'); self.assertEqual(len(p),2); self.assertEqual(p[0]['source']['general']['sourceId'],103); self.assertNotIn('window',p[0])
 def test_physical_guard(self):
  d=Device();d.sn='physical';d.auth='x';
  with self.assertRaises(ValueError):d.api(BACKUP,'PUT',{})
 def test_stale_selection(self):
  with self.assertRaises(ValueError):backup_payload(demo_snapshot()['backup'],[999],'MAIN')
if __name__=='__main__':unittest.main()
