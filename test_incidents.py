"""Transições independentes das ocorrências do HDMI."""
import json
from pathlib import Path
import unittest
from unittest.mock import patch

import monitor


class Incidents(unittest.TestCase):
    def setUp(self):
        self.app = monitor.Monitor(json.loads(Path('tests/dupla.json').read_text()), lambda body: None)
        self.a,self.b=self.app.channels
        self.now=1000
        timer=patch('monitor.time.monotonic',side_effect=lambda: self.now)
        timer.start()
        self.addCleanup(timer.stop)

    def feed(self,c,n=40,**levels):
        normal=dict(audio=-12,rf=-18,pilot=-22,rds=-34,clip=0)
        for _ in range(n):
            c.update(dict(normal,**levels))

    def visible(self,c):
        return c.incidents.visible(self.now)

    def test_independent_transitions(self):
        self.feed(self.a,audio=-40,pilot=-46,rds=-60)
        self.feed(self.b,rds=-58)
        self.now+=42
        self.feed(self.a,8,pilot=-46,rds=-60)
        self.assertEqual([(e['key'],e['state']) for e in self.visible(self.a)],
                         [('pilot','active'),('rds','active'),('audio','recent')])
        self.assertEqual(len(self.visible(self.b)),1)
        self.now+=119.99
        self.assertEqual(self.visible(self.a)[-1]['state'],'recent')
        self.now=1162
        self.assertEqual(self.visible(self.a)[-1]['state'],'resolved')
        self.assertEqual(self.visible(self.a)[-1]['seconds'],42)
        self.now=2061.99
        self.assertEqual(len(self.visible(self.a)),3)
        self.now=2062
        self.assertEqual([e['key'] for e in self.visible(self.a)],['pilot','rds'])
        self.assertEqual(self.visible(self.b)[0]['seconds'],1062)
        self.assertEqual(len(self.app.state()['log']),5)
        self.assertNotIn('incidents',self.app.state()['channels'][0])
        self.assertEqual(self.app.state(display=True)['channels'][0]['incidents'],self.visible(self.a))

    def test_sdr_failure_and_suspended_metrics(self):
        for c in (self.a,self.b):
            self.feed(c,audio=-43,pilot=-47,rds=-60)
            self.feed(c,12,rf=-80)
            c.fault('USB')
        self.now+=7
        self.a.fault('USB')
        for c in (self.a,self.b):
            stack=self.visible(c)
            self.assertEqual([e['key'] for e in stack],list(monitor.HDMI_PRIORITY))
            self.assertTrue(all(e['state']=='active' and e['seconds']==7 for e in stack))
        self.feed(self.a,1,rf=-80)
        stack=self.visible(self.a)
        self.assertEqual(stack[-1]['key'],'sdr')
        self.assertEqual(stack[-1]['state'],'recent')
        self.assertEqual(len(self.a.active),4)
        self.feed(self.a,20)
        self.assertTrue(all(e['state']=='recent' for e in self.visible(self.a)))
        self.assertTrue(all(e['state']=='active' for e in self.visible(self.b)))

    def test_recurrence_escalation_and_tuning(self):
        self.feed(self.a,audio=-40)
        self.now+=10
        self.feed(self.a,audio=-55)
        self.assertEqual(self.visible(self.a)[0]['seconds'],10)
        self.assertIn('silêncio', self.visible(self.a)[0]['label'])
        self.feed(self.a,8)
        self.now+=10
        self.feed(self.a,audio=-40)
        self.assertEqual(len(self.visible(self.a)),1)
        self.assertEqual(self.visible(self.a)[0]['seconds'],0)
        self.feed(self.b,rds=-60)
        changes=[monitor.receiver(r) for r in self.app.rows]
        changes[0]['mhz']=99.5
        self.app.receivers(changes)
        self.assertEqual(self.visible(self.a),[])
        self.assertEqual(len(self.visible(self.b)),1)
