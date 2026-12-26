"""Tempo em falha exibido ao lado do número de registros de RF."""
import tempfile
import unittest
from pathlib import Path

from appliance import History


class LogTotals(unittest.TestCase):
    now = 1800000000
    station = (3, 'Nativa', 103.1)

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.h = History(Path(folder.name)/'test.sqlite')

    def event(self, offset, key, kind, seconds=None, detail='Teste', station=None):
        self.h.collect((self.now+offset, *(station or self.station), None,
                        (key,kind,detail,seconds)))

    def logs(self, ongoing=(), **params):
        self.h.flush(self.now)
        return self.h.read('/api/logs', {'station':1, **params}, self.now, ongoing)

    def test_nativa_uses_recorded_durations_once(self):
        for i,seconds in enumerate((22,21,22,22)):
            end = -100*(4-i)
            self.event(end-22,'audio','alert')
            self.event(end,'audio','recovery',seconds)
        data = self.logs(metric='audio')
        self.assertEqual(data['count'],8)
        self.assertEqual(data['failure_time'],dict(seconds=87,active=False,partial=False))
        self.assertNotIn('failure_time',self.logs(station=0,metric='audio'))
        self.assertNotIn('failure_time',self.logs(station=999))
        self.assertEqual(self.logs(metric='pilot')['failure_time']['seconds'],0)

    def test_union_and_retune(self):
        self.event(-90,'audio','alert',detail='Áudio baixo')
        self.event(-88,'audio','alert',detail='Possível silêncio em L+R')
        self.event(-80,'pilot','alert')
        self.event(-70,'audio','recovery',20)
        self.event(-60,'pilot','recovery',20)
        self.event(-40,'sdr','fault')
        self.event(-30,'sdr','ended',10)
        other = (3,'Nova',103.1)
        self.event(-25,'rf','alert',station=other)
        self.event(-15,'rf','recovery',10,station=other)
        live = [(*other,'audio',self.now,10)]
        self.assertEqual(self.logs(live)['failure_time'],dict(seconds=40,active=False,partial=False))
        self.assertEqual(self.logs(live,metric='audio')['failure_time']['seconds'],20)
        self.assertEqual(self.logs(live,station=2)['failure_time']['seconds'],20)

    def test_page_order_and_class_do_not_truncate_time(self):
        for n in range(60):
            self.event(-10*n-3,'rf','alert')
            self.event(-10*n,'rf','recovery',3)
        for kind in ('alert','recovery',''):
            data = self.logs(kind=kind,order='asc',page=1)
            self.assertEqual(data['count'],60 if kind else 120)
            self.assertEqual(len(data['rows']),10 if kind else 50)
            self.assertEqual(data['failure_time']['seconds'],180)

    def test_window_and_live_faults(self):
        self.event(-3700,'audio','alert')
        self.event(-3590,'audio','recovery',110)
        self.event(-60,'rf','alert')
        self.event(-50,'pilot','alert')
        self.event(-10,'rf','recovery',50)
        live = [(*self.station,'pilot',self.now-1,49)]
        self.assertEqual(self.logs(live,hours=1)['failure_time'],dict(seconds=69,active=True,partial=False))
        self.assertEqual(self.logs(live,hours=1,metric='audio')['failure_time'],
                         dict(seconds=10,active=False,partial=False))
        live = [(*self.station,'pilot',self.now,4000)]
        self.assertEqual(self.logs(live,hours=1,metric='pilot')['failure_time']['seconds'],3600)

    def test_unknown_durations_do_not_invent_time(self):
        self.event(-70,'audio','alert')
        self.event(-50,'audio','recovery',-1)
        self.event(-40,'rf','alert')
        self.event(-30,'pilot','recovery',7)
        self.assertEqual(self.logs()['failure_time'],dict(seconds=7,active=False,partial=True))
        self.assertTrue(self.logs(metric='rf')['failure_time']['partial'])
        self.assertFalse(self.logs(metric='pilot')['failure_time']['partial'])
