"""Desvio relativo, piso espectral e regressão da queda de RF no canal 3."""
import contextlib
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch
import zlib

import numpy as np

import appliance
import monitor
import radio


def signal_at(hz):
    # Portadora a FS/4 + desvio, áudio de 1 kHz, piloto e ruído branco.
    t=np.arange(radio.BLOCK)/radio.FS
    mod=.5*np.sin(2*np.pi*1000*t)+.09*np.sin(2*np.pi*19000*t)
    phase=2*np.pi*((radio.RATE+hz)*t+75000*np.cumsum(mod)/radio.FS)
    samples=(10**(-23.4/20)*np.exp(1j*phase)).astype('complex64').view('f')
    u=samples*127.5+127.5+np.random.default_rng(71).normal(size=samples.shape)
    return np.clip(u,0,255).round().astype('u1').tobytes()


class Frequency(unittest.TestCase):
    def setUp(self):
        d=tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.archive=appliance.History(Path(d.name)/'data.sqlite')
        self.row=dict(json.loads(Path('tests/dupla.json').read_text())[0],
                      name='Nativa',mhz=103.1,ppm=7,gain=32.8,window=1)
        self.row['limits']['rf']=-41
        self.sent=[]
        self.c=monitor.Channel(self.row,self.sent.append,3,self.archive)
        self.normal=dict(rf=-23.4,audio=-14,pilot=-24,rds=-35,clip=0,
                         offset_hz=494.88,floor=-69.1,fading=.04)
        self.now=1800000000

    def feed(self,blocks,**custom):
        for i in range(blocks):
            with patch('monitor.time.monotonic',return_value=self.now),patch('monitor.time.time',return_value=self.now):
                self.c.update(dict(self.normal,**custom))
            self.now+=.25

    def flush(self):
        while not self.archive.queue.empty():
            self.archive.collect(self.archive.queue.get_nowait())
        self.archive.flush(int(self.now))

    def test_modulation_and_sign(self):
        for hz in [-1237.2,0,103.1,494.88]:
            m=radio.inspect(signal_at(hz))
            self.assertAlmostEqual(m['offset_hz'],hz,delta=2)
            self.assertAlmostEqual(m['rf'],-23.4,delta=.2)
            self.assertAlmostEqual(m['floor'],-69,delta=1.5)
            estimate=radio.CarrierEstimate()
            for n in range(120):
                view=estimate.observe(m,self.row,n*.25,False)
            self.assertAlmostEqual(view['ppm'],hz/103.1,delta=.02)
            self.assertEqual(view['status'],'stable')
        self.assertEqual(self.row['ppm'],7)

    def test_window_and_noise(self):
        self.feed(119)
        self.assertNotIn('ppm',self.c.carrier.current)
        self.feed(1)
        self.assertEqual(self.c.carrier.current['ppm'],4.8)
        self.feed(3,offset_hz=0)
        self.assertEqual(self.c.carrier.current['ppm'],4.8)
        self.feed(1,offset_hz=0)
        self.assertAlmostEqual(self.c.carrier.current['ppm'],4.64,places=2)
        noise=radio.inspect(radio.synthetic('noise'))
        noise['rf']=-19
        self.c.update(noise)
        self.assertEqual(self.c.carrier.current['status'],'weak')
        self.feed(120)
        self.c.fault('USB')
        self.assertNotIn('ppm',self.c.carrier.current)
        self.feed(119)
        self.assertNotIn('ppm',self.c.carrier.current)
        self.feed(1,clip=.2)
        self.assertIsNone(self.c.m)
        self.assertNotIn('ppm',self.c.carrier.current)

    def test_unstable_and_gain(self):
        self.feed(60,offset_hz=-600)
        self.feed(60,offset_hz=600)
        self.assertEqual(self.c.carrier.current['status'],'unstable')
        self.assertNotIn('ppm',self.c.carrier.current)
        self.assertEqual(self.sent,[])
        self.assertEqual(self.row['gain'],32.8)

    def test_nativa_drop_and_resume(self):
        self.feed(124)
        self.feed(12,rf=-47,floor=-67)
        self.assertEqual(self.c.carrier.current['status'],'low')
        self.assertEqual(list(self.c.active),['rf'])
        self.feed(8)
        self.assertEqual(len(self.sent),2)
        self.assertNotIn('ppm',self.c.carrier.current)
        self.flush()
        result=self.archive.read('/api/logs',{},int(self.now))
        self.assertIn('Último desvio válido +4,80 ppm',result['rows'][1][4])
        self.assertIn('Piso -67,0',result['rows'][1][4])
        with contextlib.closing(sqlite3.connect(self.archive.path)) as db:
            blob=db.execute('SELECT evidence FROM events WHERE kind="alert"').fetchone()[0]
            d=json.loads(zlib.decompress(blob))['diagnostic']
            self.assertEqual(d['status'],'low')
            self.assertNotIn('ppm',d)
            self.assertEqual(d['previous_ppm'],4.8)
        self.feed(120,offset_hz=-103.1)
        self.assertEqual(self.c.carrier.current['ppm'],-1)

    def test_persistence_retention_permissions_and_legacy(self):
        self.feed(120)
        self.flush()
        self.feed(4)
        self.flush()
        now=int(self.now)
        h=appliance.History(self.archive.path)
        data=h.read('/api/series',{},now)
        rows={r[0]:r[2:] for r in data['diagnostics']}
        self.assertEqual(rows['ppm'],(4.8,4.8,4.8))
        self.assertEqual(rows['floor'],(-69.1,-69.1,-69.1))
        params=dict(summary='1',slot='3',name='Nativa',mhz='103.1')
        self.assertEqual(h.read('/api/series',params,now)['range'],(4.8,4.8))
        self.assertEqual(h.read('/api/series',params,now,scope=[[3,'Outra',103.1]])['range'],[None,None])
        self.assertFalse(h.read('/api/series',{},now,scope=[])['diagnostics'])
        with contextlib.closing(sqlite3.connect(h.path)) as db:
            db.execute('DROP TABLE diagnostic_readings')
        h.flush(now)
        old=h.read('/api/series',{},now)
        self.assertEqual(data['rows'],old['rows'])
        self.assertFalse(old['diagnostics'])
        self.feed(4)
        self.flush()
        self.archive.flush(now+91*86400)
        with contextlib.closing(sqlite3.connect(h.path)) as db:
            self.assertEqual(db.execute('SELECT count(*) FROM diagnostic_readings').fetchone()[0],0)
