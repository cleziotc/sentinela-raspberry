from test_sessions import login
from contextlib import closing
import http.client
import json
from pathlib import Path
import runpy
import sqlite3
import tempfile
import threading
import unittest
from unittest.mock import patch
import appliance
import monitor
from scripts import updater


class Thermal(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.home = Path(d.name)
        self.db = self.home/'thermal.sqlite'
        self.cpu = self.home/'thermal_zone0'
        self.cpu.mkdir()
        (self.cpu/'type').write_text('cpu-thermal\n')
        (self.cpu/'temp').write_text('70400')
        self.key = 'thermal_zone0/cpu-thermal'
        self.t = appliance.Temperatures(self.db, self.home)

    def test_names_and_thresholds(self):
        ddr = self.home/'thermal_zone1'
        ddr.mkdir()
        (ddr/'type').write_text('ddr_thermal')
        (ddr/'temp').write_text('63300')
        for i, (kind, temp) in enumerate([('passive',85000),('hot',95000),('critical',105000)]):
            (self.cpu/f'trip_point_{i}_type').write_text(kind)
            (self.cpu/f'trip_point_{i}_temp').write_text(str(temp))
        self.t.sample(600)
        a,b = self.t.info()['sensors']
        self.assertEqual((a['label'],b['label']),('CPU','DDR'))
        self.assertEqual(a['trips'],dict(passive=85000,hot=95000,critical=105000))
        self.assertEqual(b['trips'],{})
        self.assertEqual(b['current'],63300)

    def test_midnight_and_restart(self):
        self.t.sample(86340)
        (self.cpu/'temp').write_text('77000')
        self.t.sample(86350)
        (self.cpu/'temp').write_text('61000')
        self.t.sample(86360)
        self.t.sample(86400)
        t = appliance.Temperatures(self.db,self.home)
        t.sample(86410)
        self.assertEqual(t.history[self.key][0], [86340,61000,77000,86350])
        self.assertEqual(t.info()['sensors'][0]['peak'],77000)
        t.sample(86340+86400)
        self.assertEqual(t.info()['sensors'][0]['peak'],61000)
        with closing(sqlite3.connect(self.db)) as db:
            self.assertEqual(db.execute('SELECT min(minute) FROM thermal').fetchone(), (1439,))

    def test_errors_and_gaps(self):
        self.t.sample(600)
        (self.cpu/'temp').write_text('indisponível')
        self.t.sample(660)
        self.assertIsNone(self.t.info()['sensors'][0]['current'])
        self.assertEqual(self.t.info()['sensors'][0]['peak'],70400)
        (self.cpu/'temp').unlink()
        self.t.sample(720)
        (self.cpu/'temp').write_text('72200')
        self.t.sample(780)
        self.assertEqual([r[0] for r in self.t.history[self.key]],[600,780])
        self.t.updated -= 40
        self.assertIsNone(self.t.info())

    def test_storage_recovers(self):
        with patch.object(self.t,'persist',side_effect=sqlite3.OperationalError):
            self.t.sample(600)
            self.assertFalse(self.t.info()['saved'])
            self.assertEqual(self.t.info()['sensors'][0]['current'],70400)
        self.t.sample(660)
        self.assertTrue(self.t.info()['saved'])
        self.assertEqual(len(self.t.history[self.key]),2)

    def test_http(self):
        self.t.sample(600)
        app = monitor.Monitor(json.loads(Path('tests/dupla.json').read_text()),print)
        box = appliance.Appliance('eth0',8443)
        box.thermal = self.t
        for display in (True,False):
            panel = monitor.handler(app,'' if display else 'demo',box,display)
            with monitor.ThreadingHTTPServer(('127.0.0.1',0),panel) as server:
                threading.Thread(target=server.serve_forever,daemon=True).start()
                try:
                    def get(path, auth=True):
                        with closing(http.client.HTTPConnection(*server.server_address, timeout=3)) as c:
                            h = {} if display else login(server.server_address,'demo')
                            c.request('GET',path,headers=h if auth else {})
                            r=c.getresponse()
                            return r.status,json.loads(r.read())
                    self.assertEqual(get('/state')[1]['box']['thermal'],self.t.info())
                    if display:
                        self.assertEqual(get('/thermal')[0],404)
                    else:
                        self.assertEqual(get('/thermal',False)[0],401)
                        self.assertEqual(get('/thermal')[1],self.t.history)
                finally:
                    server.shutdown()
