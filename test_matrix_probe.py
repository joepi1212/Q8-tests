import unittest
from matrix_probe import collect
class Probe(unittest.TestCase):
    def test_read_only_and_redaction(self):
        class D:
            calls=[]
            def api(self,path,method):
                self.calls.append((path,method))
                if 'matrix-detail' in path:return {'data':{'audio':{'peak':-12,'Authorization':'hidden'}}}
                return {'data':{'list':[{'interfaceId':5,'audio':{'state':1,'newLevel':-12,'token':'hidden'}}]}}
        d=D();r=collect(d)
        self.assertEqual(d.calls,[('/unico/v1/audio/matrix-detail?nodeId=1','GET'),('/unico/v1/interface/list-detail','GET')])
        self.assertEqual(r['responses']['matrix']['data']['audio'],{'peak':-12})
        self.assertEqual(r['responses']['embedded_inputs']['inputs'][0]['audio'],{'state':1,'newLevel':-12})
    def test_partial_failure(self):
        class D:
            def api(self,path,method):raise RuntimeError('secret')
        r=collect(D());self.assertEqual(len(r['errors']),2);self.assertNotIn('secret',str(r))
if __name__=='__main__':unittest.main()
