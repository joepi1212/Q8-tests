import unittest,json,urllib.request,urllib.error
from remote import Bridge,companion_header
class CopyAndRoutes(unittest.TestCase):
    def test_copy_header_and_both_directions(self):
        b=Bridge(0,token='test-token');b.start()
        try:
            b.publish({'ready':True,'remote_enabled':True,'context':'virtual:1','groups':[{'id':'abc'}]})
            headers=json.loads(companion_header(b.token))
            self.assertEqual(headers,{'Authorization':'Bearer test-token'})
            for target in ('main','backup'):
                req=urllib.request.Request(f'http://127.0.0.1:{b.port}/api/v1/groups/all/{target}',headers=headers,method='POST',data=b'{}')
                with urllib.request.urlopen(req,timeout=3) as r:self.assertEqual(r.status,202)
                self.assertEqual(b.queue.get_nowait()[1:3],('all',target.upper()))
                self.assertEqual(b.events.get(timeout=1),('POST','ALL '+target.upper(),202,'queued'))
            req=urllib.request.Request(f'http://127.0.0.1:{b.port}/api/v1/groups/all/backup',headers={'Authorization':'Bearer WRONG'},method='POST')
            with self.assertRaises(urllib.error.HTTPError) as err:urllib.request.urlopen(req,timeout=3)
            self.assertEqual(err.exception.code,401)
            event=b.events.get(timeout=1);self.assertEqual(event,('POST','ALL BACKUP',401,'Bearer token required'));self.assertNotIn('WRONG',str(event))
        finally:b.stop()
