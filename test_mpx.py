"""Referências numéricas para o MPX, sem depender de sinais locais."""
import math
import unittest
import numpy as np

import radio
from test_precision import continuous


def capture(deviation, trim=0, us=75):
    path=radio.ModulationPath()
    feed=radio.AudioFeed()
    feed.trim=trim
    feed.us=us
    for block in continuous(deviation,2):
        m=radio.inspect(block,feed,path)
    return m


def sine(dev):
    return lambda t:dev*np.sin(2*np.pi*1000*t)


class Power(unittest.TestCase):
    def test_reference_and_sliding_power(self):
        one=capture(sine(19000))
        two=capture(sine(38000))
        meter=radio.ModulationMeter()
        for i in range(239):
            meter.observe(one,i/4,False)
        partial=meter.analysis(59.5)
        self.assertIsNone(partial['power'])
        self.assertEqual(partial['seconds'],59.75)
        meter.observe(one,59.75,False)
        self.assertAlmostEqual(meter.power,0,delta=.02)
        for i in range(120):
            meter.observe(two,60+i/4,False)
        self.assertAlmostEqual(meter.power,10*math.log10(2.5),delta=.02)
        for i in range(120):
            meter.observe(two,90+i/4,False)
        report=meter.analysis(119.75)
        self.assertEqual(len(report['history']),240)
        self.assertAlmostEqual(report['power'],6.0206,delta=.02)
        self.assertEqual(report['times'][0]['seconds'],0)

    def test_composite_and_trim(self):
        tones=[(19000,1000),(6750,19000),(2400,57000),(1500,66500),(1000,76000)]
        def composite(t):
            return sum(a*np.sin(2*np.pi*f*t) for a,f in tones)
        for trim,us in [(0,75),(0,50),(5,50)]:
            m=capture(composite,trim,us)
            meter=radio.ModulationMeter(dict(radio.DEFAULT_MOD,trim=trim))
            for i in range(240):
                meter.observe(m,i/4,False)
            expected=10*math.log10(sum(a*a for a,_ in tones)/19000**2)+20*math.log10(1+trim/100)
            self.assertAlmostEqual(meter.power,expected,delta=.025)

    def test_counts_both_polarities_and_change_limits(self):
        m=capture(sine(90000))
        meter=radio.ModulationMeter(dict(radio.DEFAULT_MOD,limit=110))
        for i in range(240):
            meter.observe(m,i/4,False)
        for limit in (110,90,100):
            meter.settings['limit']=limit
            report=meter.analysis(59.75)
            self.assertEqual([r['limit'] for r in report['times']],list(dict.fromkeys([100,limit])))
            for row in report['times']:
                fraction=2/math.pi*math.acos(row['limit']/120)
                self.assertAlmostEqual(row['seconds'],60*fraction,delta=.4)
                self.assertAlmostEqual(row['percent'],100*fraction,delta=.6)
                self.assertEqual(row['marks'],'1'*240)
        # Uma correção altera conjuntamente a potência e ambas as contagens.
        m=capture(sine(73500),trim=5)
        meter=radio.ModulationMeter(dict(radio.DEFAULT_MOD,trim=5,limit=110))
        meter.observe(m,0,False)
        a,b=meter.analysis(0)['times']
        self.assertTrue(0<a['seconds']<.25)
        self.assertEqual(b['seconds'],0)

    def test_gap_low_and_startup(self):
        path=radio.ModulationPath()
        first,full=[radio.inspect(b,path=path) for b in continuous(sine(19000),2)]
        meter=radio.ModulationMeter()
        meter.observe(first,0,False)
        for i in range(1,240):
            meter.observe(full,i/4,False)
        self.assertAlmostEqual(meter.analysis(59.75)['seconds'],59.998)
        self.assertIsNone(meter.power)
        meter.observe(full,60,False)
        self.assertIsNotNone(meter.power)
        meter.observe(full,61,False)
        self.assertIsNone(meter.power)
        self.assertEqual(meter.analysis(61)['seconds'],.25)
        meter.observe(full,61.25,True)
        self.assertIsNone(meter.analysis(61.25)['times'][0]['percent'])
        self.assertEqual(meter.analysis(61.25)['seconds'],0)
        self.assertEqual(meter.analysis(121)['history'],[])
        meter.observe(full,62,False)
        meter.clear('Sem leitura')
        self.assertEqual(meter.analysis(62)['seconds'],0)

    def test_boundaries(self):
        for v in (True,None,8.05,12.1,-4.1,float('nan'),float('inf')):
            with self.assertRaises(ValueError):
                radio.mod_settings(dict(radio.DEFAULT_MOD,power_limit=v))
