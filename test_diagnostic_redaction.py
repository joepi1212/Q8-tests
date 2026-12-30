"""Run all four diagnostic file exports without a frame or a Tk desktop."""
import copy
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from app import App
from audio_tab import AudioTab
from audio_diagnostics import q8_audio_report
from diagnostic_redaction import REDACTED, redact
from level_probe_tab import LevelProbePanel
import level_probe
import matrix_probe
from test_v077 import source


class RedactionTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / 'export.json'
        self.app = SimpleNamespace(device=SimpleNamespace(auth='CANARY-auth', sn='CANARY-sn'),
                                   bridge=SimpleNamespace(token='CANARY-bridge'))
        self.payload = {'myAccess_Token': 'CANARY', 'nested': [
            {'API-Key-Backup': 'CANARY', 'peak': -12}, 'rtsp://CANARY',
            'Bearer CANARY', 'query?password=CANARY', 'CANARY' * 60]}
        dialog = patch('tkinter.filedialog.asksaveasfilename', return_value=str(self.path))
        dialog.start()
        self.addCleanup(dialog.stop)

    def saved(self):
        data = self.path.read_text(encoding='utf-8')
        self.assertNotIn('CANARY', data)
        return json.loads(data)

    def test_nested_keys_tuples_and_safe_numeric_values(self):
        keys = ['SN','StartTime','userPASSwordHash','X-API.KEY','private_key_path',
                'sessionCookie','credentials','upstreamURL','Serial-number','input_URI',
                'deviceAuthHeader','proxyPasswd','accessTOKen','https://CANARY']
        data = {k:'CANARY' for k in keys}
        data[12] = (self.payload, True, None)
        original = copy.deepcopy(data)
        result = redact(data)
        self.assertEqual(result, {12:[{'nested':[{'peak':-12}] + [REDACTED]*4}, True, None]})
        self.assertEqual(data, original)

    def test_both_probes_use_same_policy(self):
        self.assertIs(level_probe.clean, redact)
        self.assertIs(matrix_probe.sanitize, redact)
        for collect, args in [(matrix_probe.collect, ()), (level_probe.collect,(1280,))]:
            device = Mock()
            device.api.return_value = self.payload
            result = collect(device,*args)
            self.assertNotIn('CANARY', json.dumps(result))
            self.assertIn('-12', json.dumps(result))

    def test_comparison_does_not_generate_sensitive_paths(self):
        hi = {'interface_id':1,'responses':{'userToken':42,'peak':1}}
        lo = {'interface_id':1,'responses':{'userToken':12,'peak':2}}
        result = level_probe.compare(hi,lo)
        self.assertEqual(result['numeric_change_count'],1)
        self.assertNotIn('userToken',json.dumps(result))

    def test_controller_export_and_logs(self):
        a = self.app
        a.snap = self.payload
        a.maps = {1:{'main':3,'note':'CANARY-sn'}}
        a.groups = [{'name':'Wall','other':'CANARY-auth'}]
        a.logbox = Mock()
        a.logbox.get.return_value = ('Ready\nCANARY-bridge\npassword=CANARY\n'
                                     '-----BEGIN PRIVATE KEY-----\nCANARY\n-----END PRIVATE KEY-----\n'
                                     'rtsp://CANARY\nDone')
        a.log = Mock()
        original = copy.deepcopy((a.snap,a.maps,a.groups))
        App.export_diagnostics(a)
        data = self.saved()
        self.assertEqual(data['maps']['1']['main'],3)
        self.assertIn('Ready',data['log'])
        self.assertIn('Done',data['log'])
        self.assertEqual(original,(a.snap,a.maps,a.groups))

    def test_audio_fields_filtered_before_listing(self):
        x = source()
        x['audio']['myToken'] = 'CANARY'
        x['audio']['channelInfo'] = [{'privateKeyLabel':'CANARY','peak':-10}]
        report = q8_audio_report({'interfaces':[x]})
        row = report['input_audio'][0]
        self.assertNotIn('myToken', row['audio_fields'])
        self.assertEqual(row['channel_fields'],['peak'])

    def test_audio_export_filters_discovery_and_status(self):
        tab = Mock(app=self.app, network_status=Mock(return_value=[]), network=[], choices=[], panels=[])
        tab.fresh_snapshot.return_value = {}
        tab.dante.snapshot.return_value = ([],[],{'adapter':'http://CANARY'},None)
        tab.embedded_status.return_value = [self.payload]
        with patch('audio_tab.route_address',return_value='127.0.0.1'), patch('audio_tab.messagebox.showinfo'):
            AudioTab.export_audio_diagnostics(tab)
        self.assertEqual(self.saved()['control_adapter'],'127.0.0.1')

    def test_matrix_file_filters_untrusted_result(self):
        tab = Mock(app=self.app)
        report = {'responses':self.payload,'errors':{}}
        tab.probe_queue.get_nowait.return_value = (self.app.device,self.path,report,None)
        AudioTab.finish_matrix_probe(tab)
        self.assertEqual(self.saved()['responses']['nested'][0],{'peak':-12})

    def test_level_file_filters_untrusted_result(self):
        panel = Mock(app=self.app,pending=False,report=self.payload)
        LevelProbePanel.export(panel)
        self.assertEqual(self.saved()['nested'][0],{'peak':-12})
