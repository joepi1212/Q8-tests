import copy,unittest,time,os,tempfile
from types import SimpleNamespace
from unittest.mock import Mock,patch
from embedded_audio import InputAudioStatus,decode_matrix,read_matrix,route_labels,MATRIX_PATH
from test_audio_inventory import fixture

def source():
    x=fixture('Playback');x['interfaceId']=1280;x['audio']['channelInfo'][1]['isMute']=0;return x

def snapshot(x):return {'interfaces':[x]}

def no_audio(x):
    y=copy.deepcopy(x);y['audio']['actualChannelNum']=0;y['audio']['sampling']=0
    for c in y['audio']['channelInfo']:c['state']=0
    return y

class EmbeddedStatusTests(unittest.TestCase):
    def setUp(self):self.m=InputAudioStatus();self.d=object();self.x=source()
    def update(self,x):return self.m.update(self.d,snapshot(x),True)
    def test_available_lost_restored(self):
        a=self.update(self.x);self.assertEqual([r['status'] for r in a],['AVAILABLE']*2);self.assertEqual([r['sample_rate'] for r in a],[48,48]);self.assertTrue(all(r['level_dbfs'] is None for r in a))
        b=self.update(no_audio(self.x));self.assertEqual([r['id'] for r in a],[r['id'] for r in b]);self.assertEqual([r['status'] for r in b],['AUDIO_LOST']*2);self.assertTrue(all(r['sample_rate'] is None for r in b));self.assertEqual([r['status'] for r in self.update(self.x)],['AVAILABLE']*2)
    def test_video_loss_disabled_and_stale(self):
        self.update(self.x);y=copy.deepcopy(self.x);y['state']=0;self.assertEqual(self.update(y)[0]['status'],'VIDEO_LOST')
        y['state']=1;y['audio']['enable']=0;self.assertEqual(self.update(y)[0]['status'],'DISABLED');self.assertEqual(self.m.update(self.d,snapshot(y),False)[0]['status'],'UNKNOWN');self.assertEqual(self.m.update(self.d,snapshot(y),True)[0]['status'],'DISABLED')
    def test_new_connection_no_false_alarm(self):
        self.update(self.x);a=self.m.update(object(),snapshot(no_audio(self.x)),True);self.assertEqual([r['status'] for r in a],['NO_AUDIO']);self.assertEqual(a[0]['channel'],-1)
    def test_muted_test_tone(self):
        self.x['audio']['channelInfo'][0]['isMute']=1;self.x['audio']['channelInfo'][1]['testAudioEnable']=1;self.assertEqual([r['status'] for r in self.update(self.x)],['MUTED','TEST_TONE'])
    def test_no_dante_or_outputs(self):
        d=copy.deepcopy(self.x);d['interfaceId']=25602;d['auxiliaryInfo']['connectorInfo']['interfaceType']=256;d['general']['name']='Dante -1';out=copy.deepcopy(self.x);out['interfaceId']=1536;out['auxiliaryInfo']['connectorInfo']['interfaceType']=4
        self.assertEqual(len(self.m.update(self.d,{'interfaces':[self.x,d,out]},True)),2)
    def test_missing_input_is_unknown(self):
        self.update(self.x);self.assertEqual(self.m.update(self.d,{'interfaces':[]},True)[0]['status'],'UNKNOWN')
    def test_missing_audio_channel_is_unknown(self):
        self.update(self.x);y=copy.deepcopy(self.x);y['audio']['channelInfo']=[];self.assertEqual(self.update(y)[0]['status'],'UNKNOWN')

class RoutingTests(unittest.TestCase):
    def fixture(self):return {'code':0,'data':{'rowHeader':['5,0,0,1280,1','5,0,1,1280,1'],'columnHeader':['100,3002,14,25602,1','100,3002,15,25602,1'],'matrixData':[[1,0],[0,1]]}}
    def test_read_only_and_labels(self):
        dev=Mock();dev.api.return_value=self.fixture();r=read_matrix(dev);dev.api.assert_called_once_with(MATRIX_PATH,method='GET');self.assertEqual(r,{(1280,0):[(25602,14)],(1280,1):[(25602,15)]});self.assertEqual(route_labels(r,{'interfaces':[{'interfaceId':25602,'general':{'name':'Dante -1'}}]},1280,0),['Dante -1 / CH 15']);self.assertIsNone(route_labels(None,{},1280,0))
    def test_malformed_rejected(self):
        r=self.fixture();r['data']['matrixData'][0][0]=30
        with self.assertRaises(ValueError):decode_matrix(r)
        r=self.fixture();r['data']['matrixData'][0].pop()
        with self.assertRaises(ValueError):decode_matrix(r)

@unittest.skipUnless(os.environ.get('DISPLAY') or os.name=='nt','requires display')
class InputAudioUI(unittest.TestCase):
    def test_default_and_loss_feedback(self):
        from app import App
        with tempfile.TemporaryDirectory() as tmp,patch.dict(os.environ,{'APPDATA':tmp,'LOCALAPPDATA':tmp}),patch('audio_tab.Discovery') as sap,patch('audio_tab.DanteDiscovery') as native:
            a=App();a.auto.set(False)
            try:
                a.device=SimpleNamespace(host='192.0.2.1',sn='test',name='Q8');a.device.api=Mock(return_value=RoutingTests().fixture());a.online=True;a.last_readback=time.monotonic();a.snap=snapshot(source());a.audio_button.invoke();a.audio_tab.embedded.tick();a.publish();self.assertFalse(a.audio_tab.network_visible.get());sap.assert_not_called();native.assert_not_called();self.assertEqual([r['status'] for r in a.bridge.status['audio_inputs']],['AVAILABLE']*2);self.assertIn('2 available',a.audio_tab.embedded.summary.get());self.assertFalse(a.armed.get())
                a.snap=snapshot(no_audio(source()));a.audio_tab.embedded.tick();a.publish();self.assertEqual([r['status'] for r in a.bridge.status['audio_inputs']],['AUDIO_LOST']*2);self.assertIn('2 lost',a.audio_tab.embedded.summary.get());a.last_readback-=20;a.audio_tab.embedded.tick();a.publish();self.assertEqual(a.bridge.status['audio_inputs'][0]['status'],'UNKNOWN')
            finally:a.device=None;a.close()
