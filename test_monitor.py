from test_sessions import login
import copy
import http.client
import json
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch, Mock
import monitor as app
import radio


class Bench(unittest.TestCase):
    def setUp(self):
        self.rows = json.loads(Path('tests/dupla.json').read_text())
        self.sent = []
        self.m = app.Monitor(self.rows, self.sent.append)
        self.a, self.b = self.m.channels
        self.ok = dict(rf=-15, audio=-14, pilot=-24, rds=-36, clip=0)
        self.changes = [{k:copy.deepcopy(r[k]) for k in ['limits','delays']} for r in self.rows]

    def feed(self, frames, c=None, **values):
        for _ in range(frames):
            (c or self.a).update(dict(self.ok, **values))

    def test_audio_10_seconds(self):
        self.feed(39, audio=-41)
        self.assertFalse(self.sent)
        self.feed(1,audio=-41)
        self.assertIn('Áudio baixo por 10 s', self.sent[0])
        self.feed(40,audio=-41)
        self.assertEqual(len(self.sent),1)
        self.feed(7)
        self.assertEqual(len(self.sent),1)
        self.feed(1)
        self.assertIn('NORMALIZADO',self.sent[1])

    def test_reset_at_nine_seconds(self):
        self.feed(36,audio=-60)
        self.feed(1)
        self.feed(36,audio=-60)
        self.assertFalse(self.sent)
        self.feed(4,audio=-60)
        self.assertIn('silêncio',self.sent[0])

    def test_channel_isolation(self):
        self.changes[1]['delays']['audio']=1
        self.m.save(self.changes)
        for _ in range(4):
            self.feed(1,self.a,audio=-40)
            self.feed(1,self.b,audio=-40)
        self.assertEqual(len(self.sent),1)
        self.assertIn('Jovem Pan',self.sent[0])
        self.assertIn('Classic Pan',self.m.command('/status'))
        self.assertIn('RDS estimado',self.m.command('/status'))

    def test_rf_blocks_other_alarms(self):
        self.feed(55,rf=-70, audio=-52, pilot=-60, rds=-62)
        self.assertEqual(list(self.a.active),['rf'])
        self.assertEqual(len(self.sent),1)
        self.assertIn('suspensa',self.m.command('/status'))

    def test_pilot_and_rds(self):
        self.feed(20,pilot=-44,rds=-60)
        self.assertEqual(list(self.a.active),['pilot'])
        self.feed(20,pilot=-44,rds=-60)
        self.assertEqual(set(self.a.active),{'pilot','rds'})

    def test_receiver_error(self):
        self.feed(36,audio=-45)
        self.a.fault('USB')
        self.a.fault('USB')
        self.assertEqual(len(self.sent),1)
        self.feed(8,audio=-45)
        self.assertFalse(self.a.active)
        self.assertIn('retomadas',self.sent[-1])

    def test_adc_clip(self):
        self.feed(12,clip=.5)
        self.assertIn('saturação',self.a.error)
        self.assertIsNone(self.a.m)

    def test_fm(self):
        normal=radio.inspect(radio.synthetic())
        self.assertAlmostEqual(normal['pilot'],-24,delta=.5)
        self.assertAlmostEqual(normal['rds'],-36.5,delta=2)
        for mode,k,limit in [('noise','rf',-36),('mono','pilot',-45),('no_rds','rds',-50),
                             ('low','audio',-35),('silence','audio',-50)]:
            self.assertLess(radio.inspect(radio.synthetic(mode))[k],limit)

    def test_short_block(self):
        with self.assertRaises(ValueError):
            radio.inspect(b'abc')

    def test_validate(self):
        for invalid in [[],self.rows*3,[self.rows[0],dict(self.rows[1],port=self.rows[0]['port'])]]:
            with self.assertRaises(ValueError):
                app.validate(invalid)
        self.changes[1]['delays']['rds']=0
        with self.assertRaises(ValueError):
            self.m.save(self.changes)
        self.assertEqual(self.b.p['delays']['rds'],10)

    def test_unique_usb(self):
        a,b = [radio.command(r) for r in self.rows]
        self.assertEqual([a[3],b[3]],[r['port'] for r in self.rows])
        self.assertEqual([int(a[4]),int(b[4])],[88300000-radio.RATE,91100000-radio.RATE])
        self.assertNotIn('-n',a)

    def test_config(self):
        with tempfile.TemporaryDirectory() as folder:
            self.m.config = Path(folder)/'local.json'
            self.feed(39,audio=-41)
            self.changes[0]['limits']['audio']=-38
            self.m.save(self.changes)
            self.feed(1,audio=-41)
            self.assertFalse(self.sent)
            self.assertEqual(json.loads(self.m.config.read_text())[0]['limits']['audio'],-38)

    def test_http(self):
        with app.ThreadingHTTPServer(('127.0.0.1',0),app.handler(self.m,'example-test')) as srv:
            thread=threading.Thread(target=srv.serve_forever,daemon=True)
            thread.start()
            def call(method,path,headers=None,data=None):
                client=http.client.HTTPConnection(*srv.server_address,timeout=2)
                try:
                    client.request(method,path,body=data,headers=headers or {})
                    res=client.getresponse()
                    return res.status,res.read()
                finally:
                    client.close()
            try:
                self.assertEqual(call('GET','/state')[0],401)
                h=login(srv.server_address,'example-test')
                self.assertIn(b'data-api="on"',call('GET','/',h)[1])
                self.changes[0]['limits']['pilot']=-39
                body=json.dumps(self.changes)
                self.assertEqual(call('POST','/limits',h,body)[0],403)
                h['X-FM-Panel']='1'
                self.assertEqual(call('POST','/limits',h,body)[0],200)
                res=json.loads(call('GET','/state',h)[1])
                self.assertEqual(res['rows'][0]['limits']['pilot'],-39)
            finally:
                srv.shutdown()

    def test_store_forward(self):
        with tempfile.TemporaryDirectory() as folder:
            q = app.Queue(Path(folder) / 'test.db')
            q.put('1')
            q.put('2')
            with self.assertRaises(OSError):
                q.flush(Mock(side_effect=OSError))
            app.Queue(q.path).flush(self.sent.append)
            q.flush(self.sent.append)
            self.assertEqual(self.sent, ['1', '2'])

    @patch('monitor.urllib.request.urlopen')
    def test_private(self, urlopen):
        def msg(uid, chat, kind='private'):
            return dict(update_id=uid, message={'from': {'id':uid}, 'chat':{'type':kind,'id':chat}, 'text':'/status'})
        data = dict(ok=True, result=[msg(4,3),msg(4,4,'group'),msg(3,3)])
        urlopen.return_value.__enter__.return_value.read.return_value = json.dumps(data).encode()
        with patch('monitor.deliver') as send:
            self.assertEqual(app.telegram(self.m, 'fake', 3),4)
            send.assert_called_once()
            self.assertEqual(send.call_args.args[1::2],(3,True))


if __name__ == '__main__':
    unittest.main()
