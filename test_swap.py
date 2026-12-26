"""Troca de emissora. Banco temporário e envio totalmente local."""
import datetime as dt
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import appliance
import monitor
from test_bots import config


class Swap(unittest.TestCase):
    def setUp(self):
        root = tempfile.TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self.home = Path(root.name)
        self.preset = self.home/'local.json'
        rows = json.loads(Path('presets.json').read_text())
        rows[3].update(name='107 FM',mhz=107.5,enabled=True,port='123456789abc:4')
        rows[3]['limits']['audio'] = -48
        rows[3]['delays']['rf'] = 5
        monitor.write_json(self.preset,rows)
        self.t = 0
        self.epoch = dt.datetime(2026,12,25,8,tzinfo=monitor.BRASILIA).timestamp()
        for key,fn in [('time.time',lambda:self.epoch+self.t),('time.monotonic',lambda:1000+self.t)]:
            clock = patch(key,side_effect=fn)
            clock.start()
            self.addCleanup(clock.stop)
        self.history = appliance.History(self.home/'history.db')
        self.bots = monitor.Bots(self.home)
        with patch('monitor.tg_api'), patch('monitor.brasilia_now',return_value=dt.datetime.fromtimestamp(self.epoch,monitor.BRASILIA)):
            for n,channels in enumerate(([4],[1,4],[4],[1]),1):
                self.bots.configure(config(n,channels,daily_enabled=True))
        self.app = monitor.Monitor(rows,self.bots.emit,True,self.preset,self.history)
        self.app.bot = self.bots
        self.c = self.app.channels[3]
        self.rows = [monitor.receiver(p) for p in self.app.rows]
        self.rows[3].update(name='89 FM',mhz=89.5)
        self.options = {'4':dict(before=['107 FM',107.5],linked=[1,2,3],remove=[2,3],reset=True)}
        self.normal = dict(audio=-10,rf=-23,pilot=-20,rds=-33,clip=0)

    def feed(self,seconds,**values):
        for _ in range(seconds*4):
            self.t += .25
            self.c.update(dict(self.normal,**values))

    def flush(self):
        h = self.history
        while not h.queue.empty():
            h.collect(h.queue.get_nowait())
        h.flush(int(self.epoch+self.t))

    def report(self,channels=(4,),scheduled=False):
        self.flush()
        def confirm(item):
            item.last_id = self.history.last_id
            item.set()
        with patch.object(self.history.queue,'put_nowait',side_effect=confirm):
            if scheduled:
                when = dt.datetime.fromtimestamp(self.epoch+self.t,monitor.BRASILIA)
                self.assertTrue(self.bots.items[0].schedule_once(self.app,when))
                return self.sent(1,'private')[0]
            return self.app.command('/falhas',channels)

    def sent(self,n,key='group'):
        with patch('monitor.deliver') as deliver:
            self.bots.items[n-1].flush(key)
        return [call.args[2] for call in deliver.call_args_list]

    def test_open_alarm_and_persistence(self):
        self.feed(30,rf=-70)
        self.assertIn('ALERTA',self.sent(1)[0])
        notes = []
        self.assertEqual(self.app.receivers(self.rows,self.options,notes),[4])
        self.assertIn('Bot 3 desativado',' '.join(notes))
        self.assertEqual(self.sent(2),[])
        self.assertEqual(self.sent(3),[])
        closed, = self.sent(1)
        self.assertIn('107 FM',closed)
        self.assertIn('Monitoramento encerrado por alteração de sintonia',closed)
        self.assertIn('00:00:30',closed)
        self.assertNotIn('NORMALIZADO',closed)
        self.assertNotIn('Retorno',closed)
        self.assertFalse(self.c.incidents.rows)
        self.feed(10)
        for cmd in ('/status','/ultimo'):
            self.assertIn('89 FM',self.app.command(cmd,[4]))
            self.assertNotIn('107 FM',self.app.command(cmd,[4]))
        report = self.report()
        self.assertNotIn('parcial',report)
        self.assertIn('fim do monitoramento',report)
        self.assertEqual(report.graphic['total'],'00:00:30')
        current,old = report.graphic['panels']
        self.assertEqual((current['previous'],current['availability']),(False,'100,00%'))
        self.assertEqual((old['previous'],old['availability'],old['monitored']),(True,'0,00%','00:00:30'))
        self.assertNotIn('107 FM',self.report([1]))
        logs = self.history.read('/api/logs',{'kind':'ended'},int(self.epoch+self.t))
        self.assertEqual(len(logs['stations']),2)
        self.assertEqual(logs['rows'][0][-1],30)
        self.assertEqual(next(r[2] for r in logs['stations'] if r[0]==logs['rows'][0][1]),'107 FM')
        self.assertEqual(self.history.read('/api/logs',{'kind':'recovery'},int(self.epoch+self.t))['count'],0)
        restored = monitor.Monitor(json.loads(self.preset.read_text()),print,True,self.preset)
        self.assertEqual(restored.rows,self.app.rows)
        self.assertEqual(restored.rows[3]['limits']['audio'],-35)
        self.assertEqual(restored.rows[3]['delays']['rf'],3)
        bots = monitor.Bots(self.home).public()
        self.assertEqual([b['stations'] for b in bots],[[4],[1],[],[1]])
        self.assertFalse(bots[2]['enabled'])
        self.assertTrue(bots[2]['configured'])
        self.feed(4,rf=-70)
        self.assertIn('89 FM',self.sent(1)[0])
        self.assertFalse(self.sent(2)+self.sent(3)+self.sent(4))

    def test_scheduled_day_six_and_eighteen_hours(self):
        # Mesmo relógio e caminho de gravação, com uma leitura a cada 4 s.
        def run(seconds):
            for _ in range(seconds//4):
                self.t += 4
                self.c.update(self.normal.copy())
                if self.t%3600==0:
                    self.flush()
        self.feed(30,rf=-60)
        self.feed(2)
        run(21600-32)
        self.options['4'].update(reset=False,remove=[])
        self.app.receivers(self.rows,self.options)
        self.assertEqual(self.c.p['limits']['audio'],-48)
        self.feed(4)
        run(64800-4)
        report = self.report(scheduled=True)
        self.assertEqual(report.graphic['total'],'00:00:30')
        current,old = report.graphic['panels']
        self.assertEqual((current['monitored'],current['availability']),('18:00:00','100,00%'))
        self.assertEqual((old['monitored'],old['availability']),('06:00:00','99,86%'))
        self.assertIn('107 FM',report)
        self.assertGreater(len(monitor.render(report.graphic)),5000)
        self.assertEqual(self.report().graphic['panels'],report.graphic['panels'])
        self.t += 21601
        self.assertNotIn('107 FM',self.report())

    def test_station_without_faults_offline_gap_and_disabled(self):
        self.feed(12)
        self.t += 600
        self.feed(6)
        self.app.receivers(self.rows,self.options)
        self.feed(8)
        self.rows[3]['enabled']=False
        self.app.receivers(self.rows,{})
        self.t += 30
        report = self.report()
        self.assertEqual(sorted(p['monitored'] for p in report.graphic['panels']),['00:00:08','00:00:18'])
        self.assertTrue(all(p['previous'] for p in report.graphic['panels']))

    def test_overlap_disabled_and_repeated_fault(self):
        self.feed(12,audio=-60,pilot=-46)
        self.c.fault('USB')
        for _ in range(3):
            self.t += 3
            self.c.fault('USB')
        rows = [monitor.receiver(p) for p in self.app.rows]
        rows[3]['enabled'] = False
        self.app.receivers(rows,{})
        report = self.report()
        self.assertIn('3 ocorrências',report)
        self.assertEqual(report.graphic['total'],'00:00:21')
        self.assertEqual(report.graphic['panels'][0]['monitored'],'00:00:21')

    def test_rename_and_failed_save(self):
        self.feed(8,rf=-80)
        before = monitor.Bots(self.home).public()
        self.rows[3]['mhz'] = 107.5
        self.options['4']['linked'] = [1]
        with self.assertRaises(ValueError):
            self.app.receivers(self.rows,self.options)
        self.options['4']['linked'] = [1,2,3]
        write = monitor.write_json
        def fail(path,data):
            if path==self.app.rf_path:
                raise OSError('falha simulada')
            write(path,data)
        with patch('monitor.write_json',side_effect=fail),self.assertRaises(OSError):
            self.app.receivers(self.rows,self.options)
        self.assertEqual(monitor.Bots(self.home).public(),before)
        self.assertEqual(json.loads(self.preset.read_text())[3]['limits']['audio'],-48)
        self.assertIn('rf',self.c.active)
        self.assertEqual(self.app.receivers(self.rows,self.options),[])
        self.assertFalse(self.c.active)
        self.assertEqual(self.report().graphic['total'],'00:00:08')

    def test_no_estimate_without_coverage(self):
        station = (4,'107 FM',107.5)
        report = monitor.daily_notice(100,[],[(*station,'audio',90,30)],[])
        self.assertEqual(report.graphic['panels'][0]['availability'],'—')

    def test_more_than_eight_stations_and_compact_caption(self):
        coverage = {(4,'Emissora '+str(i)+' com um nome comprido',88+i):[(200,300)]
                    for i in range(10)}
        report = monitor.daily_notice(400,[],[],[],coverage=coverage)
        bot = self.bots.items[0]
        with patch.object(self.app,'daily',return_value=report):
            when = dt.datetime.fromtimestamp(self.epoch+86400,monitor.BRASILIA)
            self.assertTrue(bot.schedule_once(self.app,when))
            self.assertFalse(bot.schedule_once(self.app,when))
        pages = self.sent(1,'private')
        self.assertEqual([len(item.graphic['panels']) for item in pages],[8,2])
        self.assertTrue(all(n.graphic['stations']==[4] for n in pages))
        with patch('monitor.telegram_photo') as photo, patch('monitor.tg_api') as api:
            monitor.deliver('mock',123,pages[0])
            api.assert_not_called()
            self.assertLess(len(photo.call_args.args[2]['caption']),1024)
