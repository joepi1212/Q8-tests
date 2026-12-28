import unittest,copy
from unittest.mock import Mock
from level_probe import *
from test_v077 import source
class ProbeTests(unittest.TestCase):
    def test_exact_get_allowlist_and_redaction(self):
        x=source();x['audio']['peakCandidate']=-12;x['token']='secret';x['uri']='http://secret';d=Mock();d.api.side_effect=[{'data':{'list':[x]}},{'data':{'url':'http://secret','streamType':1}},{'data':{'peakCandidate':-12}}]
        r=collect(d,1280);self.assertEqual([(c.args[0],c.kwargs) for c in d.api.call_args_list],[(INPUTS,{'method':'GET'}),(STREAM_LIST,{'method':'GET'}),(STREAM+'?interfaceId=1280',{'method':'GET'})]);self.assertNotIn('secret',str(r));self.assertEqual(r['responses']['input']['audio']['peakCandidate'],-12)
    def test_comparison_and_carrier(self):
        x=source();high={'interface_id':1280,'responses':{'input':x,'stream':{'unknown':5}}};low=copy.deepcopy(high);low['responses']['stream']['unknown']=2
        r=compare(high,low);self.assertTrue(r['carrier_stable']);self.assertEqual(r['numeric_changes'],[{'path':'/stream/unknown','high':5,'low':2}]);low['responses']['input']['audio']['actualChannelNum']=0;self.assertFalse(compare(high,low)['carrier_stable'])
    def test_candidate_selection_and_failures(self):
        x=source();self.assertEqual(candidates({'interfaces':[x]}),[(1280,'Playback')]);d=Mock();d.api.side_effect=OSError('secret');r=collect(d,1280);self.assertEqual(len(r['errors']),3);self.assertNotIn('secret',str(r));self.assertFalse(compare(r,r)['carrier_stable'])
        with self.assertRaises(ValueError):collect(d,'1280')
