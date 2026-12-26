"""Relógio simulado com blocos completos de 250 ms, sem rede nem receptor."""
import datetime as dt
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import appliance
import monitor
import radio


class Timing(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.archive = appliance.History(Path(tmp.name)/'history.db')
        self.messages = []
        config = json.loads(Path('tests/dupla.json').read_text())
        self.app = monitor.Monitor(config,self.messages.append,True,history=self.archive)
        self.channel = self.app.channels[1]
        self.start = dt.datetime(2026,12,25,6,25,18,tzinfo=monitor.BRASILIA).timestamp()
        self.t = 0
        for name,base in [('time.time',lambda:self.start),('time.monotonic',lambda:1000)]:
            clock = patch(name,side_effect=lambda base=base:base()+self.t)
            clock.start()
            self.addCleanup(clock.stop)

    def feed(self, seconds, **values):
        normal = dict(audio=-13,rf=-18,pilot=-23,rds=-35,clip=0)
        for _ in range(int(seconds/radio.STEP)):
            self.t += radio.STEP
            self.channel.update(dict(normal,**values))

    def visible(self, **kwargs):
        return self.app.state(**kwargs)['channels'][1]['incidents']

    def flush(self):
        h = self.archive
        while not h.queue.empty():
            h.collect(h.queue.get_nowait())
        h.flush(int(self.start+self.t))

    def report(self):
        self.flush()
        def confirm(barrier):
            barrier.last_id = self.archive.last_id
            barrier.set()
        with patch.object(self.archive.queue,'put_nowait',side_effect=confirm):
            return self.app.command('/falhas')

    def test_jovem_pan(self):
        self.feed(9.75,audio=-55.1)
        self.assertFalse(self.messages)
        self.assertFalse(self.visible(web=True))
        self.feed(.25,audio=-55.1)
        self.assertEqual(len(self.messages),1)
        self.assertEqual(self.visible(display=True)[0]['seconds'],10)
        self.assertIn('Início  25/12 06:25:18',self.messages[0])
        self.assertIn('Alerta  25/12 06:25:28',self.messages[0])
        self.feed(5,audio=-55.1)
        self.feed(1.75)
        self.assertEqual(len(self.messages),1)
        self.assertEqual(self.visible(web=True)[0]['state'],'active')
        self.assertEqual(self.report().graphic['total'],'00:00:15')
        self.feed(.25)
        self.assertEqual(len(self.messages),2)
        notice = self.messages[-1]
        for line in ('Início  25/12 06:25:18','Alerta  25/12 06:25:28',
                     'Retorno  25/12 06:25:33','Duração  00:00:15'):
            self.assertIn(line,notice)
        g = notice.graphic
        self.assertEqual((g['start_age'],g['end_age'],g['duration']),(17,2,'00:00:15'))
        self.assertEqual(g['at'],'25/12 06:25:35')
        self.assertEqual(g['returned'],'25/12 06:25:33')
        self.assertGreater(len(monitor.render(g)),5000)
        self.assertEqual(self.visible(display=True),self.visible(web=True))
        e = self.visible(web=True)[0]
        self.assertEqual((e['since'],e['until'],e['seconds']),('06:25:18','06:25:33',15))
        report = self.report()
        self.assertIn('25/12 06:25:18',report)
        self.assertEqual(report.graphic['total'],'00:00:15')
        logs = self.archive.read('/api/logs',{'order':'asc'},int(self.start+self.t))['rows']
        self.assertEqual([(r[0]-self.start,r[3],r[-1]) for r in logs],
                         [(0,'alert',None),(15,'recovery',15)])
        self.assertIn('06:25:28',logs[0][4])

    def test_false_start_and_interrupted_return(self):
        self.feed(9,audio=-54)
        self.feed(1)
        self.feed(10,audio=-55)
        self.feed(1.75)
        self.feed(.25,audio=-34.5)  # Ainda não atingiu a margem de 1 dB.
        self.feed(1)
        self.feed(2,audio=-54)
        self.assertEqual(len(self.messages),1)
        self.feed(2)
        self.assertEqual(len(self.messages),2)
        self.assertIn('Início  25/12 06:25:28', self.messages[-1])
        self.assertEqual(self.messages[-1].graphic['duration'],'00:00:15')

    def test_midnight_and_overlapping_metrics(self):
        self.start = dt.datetime(2026,12,25,23,59,54,tzinfo=monitor.BRASILIA).timestamp()
        self.feed(12,pilot=-40,rds=-60)
        self.feed(2)
        self.assertEqual([g.graphic['trigger'] for g in self.messages[:2]],
                         ['25/12 23:59:59','26/12 00:00:04'])
        self.assertEqual([g.graphic['duration'] for g in self.messages[2:]],['00:00:12']*2)
        self.assertEqual(self.report().graphic['total'],'00:00:12')
        self.feed(3,rf=-60)
        self.feed(2)
        self.assertEqual(self.messages[-1].graphic['duration'],'00:00:03')
        self.assertEqual(self.report().graphic['total'],'00:00:15')

    def test_rf_interruption_and_escalation(self):
        self.feed(9,audio=-43)
        self.feed(1,rf=-60)
        self.feed(10,audio=-43)
        self.feed(10,audio=-55)
        self.feed(2)
        self.assertEqual(len({m.graphic['event_id'] for m in self.messages}),1)
        self.assertEqual(self.messages[-1].graphic['onset'],'25/12 06:25:28')
        self.assertEqual(self.messages[-1].graphic['duration'],'00:00:20')
        self.assertEqual(self.report().graphic['total'],'00:00:20')

    def test_fault_resets_pending_return(self):
        self.feed(10,audio=-54)
        self.feed(1)
        self.channel.fault('USB')
        self.t += 4
        self.feed(2)
        self.assertEqual(self.messages[-1].graphic['duration'],'00:00:15')
        self.assertNotIn('trigger', self.messages[-2].graphic)
        self.assertEqual(self.messages[-2].graphic['duration'],'00:00:04')

    def test_long_trigger_and_24h_cut(self):
        self.channel.p['delays']['audio'] = 90
        self.feed(90,audio=-55)
        self.feed(2)
        self.assertEqual(self.messages[0].graphic['start_age'],90)
        self.assertGreater(len(monitor.render(self.messages[0].graphic)),5000)
        self.assertEqual(self.report().graphic['total'],'00:01:30')
        # Os primeiros 30 s já ficaram fora das últimas 24 h.
        self.t = 86430
        self.assertEqual(self.report().graphic['total'],'00:01:00')
