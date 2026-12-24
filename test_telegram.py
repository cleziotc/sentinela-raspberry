"""Cartões, períodos e migração. Nunca envia ao Telegram real."""
import json
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch,Mock

import appliance
import monitor


class Reports(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name)/'events.db'
        self.h = appliance.History(self.path)
        self.sent = []
        self.m = monitor.Monitor(json.loads(Path('tests/dupla.json').read_text()), self.sent.append, True, history=self.h)
        self.stations = [(i,p['name'],p['mhz']) for i,p in enumerate(self.m.rows,1)]
        self.now = 1800000000
        self.normal = dict(audio=-10,pilot=-23,rds=-38,rf=-25,clip=0)

    def feed(self,n=1,**changes):
        for _ in range(n):
            self.m.channels[0].update(dict(self.normal,**changes))

    def flush(self):
        while not self.h.queue.empty():
            self.h.collect(self.h.queue.get_nowait())
        self.h.flush(self.now)

    def test_clock_and_recovery(self):
        with patch('time.monotonic',return_value=100) as tick, patch('time.time',return_value=self.now) as clock:
            self.feed(40,audio=-44)
            tick.return_value+=10
            clock.return_value+=10
            self.feed(40,audio=-60)
            tick.return_value+=5
            clock.return_value+=5
            self.feed(8)
            self.now+=15
            self.flush()
        self.assertIn('Duração  00:00:15',self.sent[-1])
        self.assertIn('silêncio',self.sent[-1])
        self.assertEqual(self.m.channels[0].incidents.visible(115)[0]['seconds'],15)
        log=self.h.read('/api/logs',{'kind':'recovery'},self.now)
        self.assertEqual(log['rows'][0][5],15)
        closed,partial=self.h.day(self.now,self.h.last_id,[])
        self.assertFalse(partial)
        self.assertEqual(len(closed),1)
        self.assertEqual(closed[0][-1],15)

    def test_legacy_logs(self):
        with sqlite3.connect(self.path) as db:
            db.execute('CREATE TABLE events(id INTEGER PRIMARY KEY,ts INTEGER,station INTEGER,metric TEXT,kind TEXT,detail TEXT)')
            db.executemany('INSERT INTO events(ts,station,metric,kind,detail) VALUES(?,?,?,?,?)',[
                (self.now-3610,1,'audio','alert','Áudio baixo por 10 s'),
                (self.now-3605,1,'audio','alert','Possível silêncio em L+R por 10 s'),
                (self.now-3595,1,'audio','recovery','Normalizado'),
                (self.now-3590,2,'audio','recovery','Sem início')])
        self.flush()
        self.h=appliance.History(self.path)
        self.flush()
        rows=self.h.read('/api/logs',dict(hours=1,kind='recovery'),self.now)['rows']
        self.assertEqual([r[-1] for r in rows],[-1,15])

    def test_day_overlaps_and_boundary(self):
        a,b=self.stations
        closed=[(*a,'rf',self.now-86390,200),(*a,'audio',self.now-10,30),(*b,'pilot',self.now-10,15)]
        active=[(*a,'sdr',self.now,20)]
        report=monitor.daily_notice(self.now,self.stations,closed,active)
        self.assertIn('4 ocorrências', report)
        self.assertIn('1 em andamento', report)
        self.assertEqual(report.graphic['total'],'00:00:50')
        self.assertEqual([p['total'] for p in report.graphic['panels']],['00:00:50','00:00:15'])
        self.assertIn('24:00:00',monitor.daily_notice(self.now,self.stations,[],[(*a,'rf',self.now,90000)]))
        self.assertIn('Nenhuma falha registrada',monitor.daily_notice(self.now,self.stations,[],[]))
        self.assertIn('/falhas 2',monitor.daily_notice(self.now,self.stations,closed*2,[]))

    def test_report_cut(self):
        with patch('time.time',return_value=self.now):
            self.m.channels[0].fault('USB')
            self.flush()
            cutoff=self.h.last_id
            self.feed()
            self.flush()
            active=[(*self.stations[0],'sdr',self.now,1)]
            self.assertEqual(self.h.day(self.now,cutoff,active),([],False))
            self.assertTrue(self.h.day(self.now,cutoff,[])[1])
            with patch.object(self.h.queue,'put_nowait',side_effect=self.mark):
                self.assertIn('1 ocorrência',self.m.command('/falhas'))

    def mark(self,barrier):
        barrier.last_id=self.h.last_id
        barrier.set()

    def test_charts(self):
        self.feed(40,audio=-45)
        self.feed(8)
        self.m.channels[0].fault('USB')
        self.feed()
        for message in [*self.sent,self.m.command('/status'),monitor.daily_notice(self.now,self.stations,[],[])]:
            image=monitor.render(message.graphic)
            self.assertTrue(image.startswith(b'\x89PNG'))
            self.assertGreater(len(image),5000)

    @patch('monitor.urllib.request.urlopen')
    def test_multipart_and_fallback(self,open_url):
        open_url.return_value.__enter__.return_value.read.return_value=b'{"ok":true}'
        self.m.channels[0].p['name']='A & <FM>'
        self.feed(40,audio=-45)
        with patch('monitor.tg_api') as api:
            monitor.deliver('fake',-100,self.sent[-1])
            api.assert_not_called()
            req=open_url.call_args.args[0]
            self.assertTrue(req.full_url.endswith('/sendPhoto'))
            self.assertIn(b'\x89PNG',req.data)
            self.assertIn(b'A &amp; &lt;FM&gt;',req.data)
            self.assertNotIn(b'reply_markup',req.data)
            open_url.side_effect=TimeoutError()
            with self.assertRaises(TimeoutError):
                monitor.deliver('fake',12,self.sent[-1],True)
            api.assert_not_called()
            open_url.side_effect=None
            open_url.return_value.__enter__.return_value.read.return_value=b'{"ok":false}'
            monitor.deliver('fake',12,self.sent[-1],True)
            self.assertEqual(api.call_args.args[1],'sendMessage')
            self.assertIn('ALERTA',api.call_args.kwargs['text'])
            self.assertIn('/falhas',str(api.call_args.kwargs['reply_markup']))

    def test_queue_compatibility(self):
        with sqlite3.connect(self.path) as db:
            db.execute('CREATE TABLE outbox(id INTEGER PRIMARY KEY AUTOINCREMENT, body TEXT)')
            db.execute("INSERT INTO outbox(body) VALUES ('anterior')")
        self.feed(40,audio=-44)
        monitor.Queue(self.path).put(self.sent[-1])
        messages=[]
        monitor.Queue(self.path).flush(messages.append)
        self.assertEqual(messages[0],'anterior')
        self.assertEqual(messages[1].graphic,self.sent[-1].graphic)

    @patch('monitor.deliver')
    @patch('monitor.tg_api')
    def test_report_private_only(self,api,deliver):
        def cmd(uid,kind='private'):
            return dict(update_id=uid,message={'from':{'id':uid},'chat':{'type':kind,'id':uid},'text':'/falhas 2'})
        api.return_value=[cmd(1),cmd(2,'group'),cmd(2)]
        with patch.object(self.m,'daily',return_value='Resumo') as report:
            self.assertEqual(monitor.telegram(self.m,'fake',2),3)
        report.assert_called_once_with(2)
        deliver.assert_called_once_with('fake',2,'Resumo',True)
