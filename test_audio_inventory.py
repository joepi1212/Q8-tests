import unittest,base64
from audio_inventory import inventory,edid_audio
# Capture-derived GFX A fields, shortened to the relevant schema.
def fixture(name='GFX A'):
    edid='AP///////wA59l7kAQEBAQIfAQTCAAB4Gu6Ro1RMmSYPUFQhCAAxQEVAYUCBgAEBAQEBAQEBAjqAGHE4LUBYLEUAuoghAAAeAjqAGHE4LUBYLEUAuoghAAAeAAAA/ABHRlggQQogICAgICAgAAAA/QAX8A//PAAKICAgICAgAW0CAzTwJgkHB00CAHcDDAATALg8L8hqAQMEgUEAFgYIAFZYAGfYXcQBeIAD4Q/hBuEF4gBPAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAdw=='
    return {'interfaceId':0,'general':{'name':name},'state':1,'auxiliaryInfo':{'connectorInfo':{'interfaceType':2}},'fileInfo':{'edidData':edid},'audio':{'enable':1,'isAudioSource':1,'actualChannelNum':2,'sampling':48,'channelInfo':[{'channelIndex':i,'channelLabel':f'Channel {i+1}','isValid':1,'state':int(i<2),'isMute':int(i==1)} for i in range(8)]}}
class InventoryTests(unittest.TestCase):
    def test_capture(self):
        x=fixture();self.assertTrue(edid_audio(x['fileInfo']['edidData']));rows=inventory({'interfaces':[x]});self.assertEqual(len(rows),2);self.assertEqual(rows[1].status,'MUTED');self.assertEqual(rows[0].kind,'Embedded input')
    def test_disabled_and_output(self):
        x=fixture();x['audio']['enable']=0;self.assertFalse(inventory({'interfaces':[x]}));x['audio']['enable']=1;x['auxiliaryInfo']['connectorInfo']['interfaceType']=1;self.assertFalse(inventory({'interfaces':[x]}))
    def test_dante_rx(self):
        x=fixture('Dante RX');x['state']=0;x['fileInfo']={};r=inventory({'interfaces':[x]});self.assertEqual(len(r),2);self.assertEqual(r[0].kind,'Dante RX (reported)');self.assertEqual(r[0].edid,'Unknown / N/A')
    def test_unknown(self):self.assertIsNone(edid_audio('bad'))
    def test_no_audio_edid(self):
        x=fixture();b=bytearray(base64.b64decode(x['fileInfo']['edidData']));b[126]=0;x['fileInfo']['edidData']=base64.b64encode(b[:128]).decode();self.assertFalse(inventory({'interfaces':[x]}))
