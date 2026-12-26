"""Regressão de persistência, privacidade e retenção do histórico local."""
from test_sessions import login
import http.client
import json
import sqlite3
import tempfile
import threading
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

import appliance
import monitor


class HistoryTest(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.folder = Path(d.name)
        self.path = self.folder/'archive.sqlite'
        self.thermal = appliance.Temperatures(self.folder/'thermal.sqlite', self.folder)
        self.h = appliance.History(self.path, self.thermal)
        self.m = monitor.Monitor(json.loads(Path('tests/dupla.json').read_text()),lambda _:None,True,history=self.h)
        self.a, self.b = self.m.channels
        self.now = 1800000000
        self.normal = dict(rf=-19, audio=-15, pilot=-23, rds=-35, rds_floor=-59, clip=0)

    def feed(self, channel, n=1, **changes):
        with patch('monitor.time.time',return_value=self.now):
            for _ in range(n):
                channel.update(dict(self.normal, **changes))

    def save(self):
        while not self.h.queue.empty():
            self.h.collect(self.h.queue.get_nowait())
        self.h.flush(self.now)

    def query(self, route='series', **params):
        return appliance.History(self.path,self.thermal).read('/api/'+route,params,self.now)

    def test_minute_merge_gap_restart_and_rename(self):
        self.feed(self.a,2,rf=-20)
        self.feed(self.b,rf=-23)
        self.save()
        self.now+=10
        self.feed(self.a,rf=-17)
        self.save()
        self.now+=120
        self.feed(self.a,rf=-25)
        self.save()
        data=self.query(hours=1)
        self.assertEqual([row[:4] for row in data['rows']],[(57,-20,-19,-17),(59,-25,-25,-25)])
        self.assertEqual(self.query(station=data['stations'][1][0])['rows'][0][1],-23)
        self.assertEqual(self.query(hours=2160)['rows'][0][1:4],(-25,-20.5,-17))
        self.a.p['name']='Nova'
        self.feed(self.a,rf=-28)
        self.save()
        self.assertEqual(len(self.query()['stations']),3)
        self.assertEqual(self.query()['rows'][0][1],-28)

    def test_suspension_invalid_blocks_and_classification(self):
        self.feed(self.a,12,rf=-70)
        self.feed(self.b,40,audio=-55,pilot=-48)
        self.feed(self.b,8)
        self.now+=60
        self.feed(self.a,4,clip=.2)
        self.save()
        data=self.query()
        self.assertEqual(data['rows'][0][4:7],(None,None,None))
        self.assertEqual(data['rows'][1][1:4],(None,None,None))
        self.assertAlmostEqual(data['rows'][1][-1],.2)
        self.assertEqual(self.query('logs',station=data['station'])['count'],2)
        self.assertEqual(self.query('logs',metric='sdr',kind='fault')['count'],1)
        self.assertEqual(self.query('logs',metric='audio',kind='alert')['count'],1)
        self.assertEqual(self.query('logs',kind='recovery')['count'],2)
        self.assertEqual(self.query('logs',order='asc')['rows'][0][2],'rf')
        self.assertEqual(self.query('logs')['rows'][0][2],'sdr')
        self.assertEqual(self.m.state(web=True)['channels'][0]['incidents'],self.m.state(display=True)['channels'][0]['incidents'])

    def test_rolling_90_days(self):
        zone=self.folder/'thermal_zone0'
        zone.mkdir()
        (zone/'type').write_text('cpu')
        (zone/'temp').write_text('61200')
        self.thermal.sample(self.now)
        self.feed(self.a,12,rf=-75)
        self.save()
        self.now+=90*86400-60
        self.thermal.sample(self.now)
        self.save()
        self.assertEqual(self.query('logs',hours=2160)['count'],1)
        self.assertEqual(self.query(hours=2160)['rows'][0][0],0)
        self.assertEqual(len(self.query(hours=2160)['heat']),2)
        self.now+=60
        self.thermal.sample(self.now)
        self.save()
        for path,table in [(self.path,'readings'),(self.path,'events'),(self.path,'stations'),(self.thermal.path,'thermal')]:
            with closing(sqlite3.connect(path)) as db:
                self.assertEqual(db.execute('SELECT count(*) FROM '+table).fetchone()[0],2 if table=='thermal' else 0)

    def test_pagination_and_bad_filter(self):
        for n in range(57):
            self.h.collect((self.now,1,'Test',88.3,'',('rf','alert',str(n))))
        self.save()
        self.assertEqual(self.query('logs')['rows'][0][4],'56')
        self.assertEqual(len(self.query('logs',page=1)['rows']),7)
        for bad in [dict(page=-1),dict(kind="x"),dict(metric="x"),dict(hours=2161),dict(station=-1)]:
            with self.assertRaises(ValueError):
                self.query('logs',**bad)

    def test_http_history_authenticated_network_only(self):
        self.feed(self.a)
        self.save()
        for local in (False,True):
            panel=monitor.handler(self.m,'' if local else 'test',display=local)
            with monitor.ThreadingHTTPServer(('127.0.0.1',0),panel) as server:
                threading.Thread(target=server.serve_forever,daemon=True).start()
                try:
                    headers = {} if local else login(server.server_address,'test')
                    def status(url,auth=True):
                        with closing(http.client.HTTPConnection(*server.server_address,timeout=3)) as c:
                            c.request('GET',url,headers=headers if auth else {})
                            response=c.getresponse()
                            response.read()
                            return response.status
                    for url in ('/analiticos','/logs','/api/series?hours=2160','/api/logs','/api/logs?station=1&metric=audio'):
                        self.assertEqual(status(url,False),404 if local else 401 if url.startswith('/api/') else 303)
                        self.assertEqual(status(url),404 if local else 200)
                    self.assertEqual(status('/api/series?hours=-2'),404 if local else 400)
                finally:
                    server.shutdown()
