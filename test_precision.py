"""I/Q contínuo, com fase preservada de um bloco para o seguinte."""
import unittest
import numpy as np
import radio


def continuous(deviation, blocks, jump=None):
    phase = 0.
    for j in range(blocks):
        t = (np.arange(radio.BLOCK)+j*radio.BLOCK)/radio.FS
        hz = radio.RATE + 1400 + deviation(t)
        if jump:
            hz += jump[1]*(t>=jump[0])
        phi = phase + (2*np.pi/radio.FS)*np.cumsum(hz)
        phase = phi[-1]%(2*np.pi)
        iq = (.65*np.exp(1j*phi)).astype('complex64').view('f')
        yield np.rint(127.5*(1+iq)).astype('u1').tobytes()


def tone(f):
    return lambda t:75000*np.sin(2*np.pi*f*t)


class Precision(unittest.TestCase):
    def test_bass(self):
        for hz in (20,22,26,30,30.1,59.95):
            path = radio.ModulationPath()
            for b in continuous(tone(hz),4):
                m = radio.inspect(b,path=path)['mpx']
                self.assertFalse(m['transition'],hz)
                self.assertAlmostEqual(max(m['positive'],-m['negative']),100,delta=.75)
                self.assertAlmostEqual(m['robust'],100,delta=.65)

    def test_boundary_pulse(self):
        for ms in (-1.25,-.75,0,.75,1.25):
            def pulse(t):
                u=t-.25-ms/1000
                return (45000+45000*np.exp(-.5*(u/.00009)**2))*np.cos(2*np.pi*1000*u)
            path=radio.ModulationPath()
            meter=radio.ModulationMeter()
            for j,b in enumerate(continuous(pulse,2)):
                m=radio.inspect(b,path=path)
                meter.observe(m,j*.25,False)
                self.assertIn('total',meter.current)
                self.assertAlmostEqual(max(x[2] for x in m['fast']),m['mpx']['positive']*.75,delta=.01)
            self.assertAlmostEqual(meter.current['peak'],120,delta=.4)
            self.assertTrue(113<meter.current['robust']<119)

    def test_carrier_step_and_return(self):
        for when,hz in [(.25,500),(.25,-1500),(.25,3000),(.375,3000)]:
            meter=radio.ModulationMeter()
            path=radio.ModulationPath()
            for j,b in enumerate(continuous(tone(1000),4,(when,hz))):
                m=radio.inspect(b,path=path)
                meter.observe(m,j*.25,False)
                if j==1:
                    self.assertIsNone(path.tail)
                    self.assertEqual(meter.current,dict(quality='Salto de sintonia'))
                    self.assertFalse(meter.frames)
                    frame=radio.Stereo().frame(np.zeros(radio.RATE//4),bytes(16000),75,
                                                dict(m,serial=9),-85)
                    self.assertTrue(np.isnan(radio.FRAME.unpack_from(frame)[5]))
                else:
                    self.assertAlmostEqual(meter.current['total'],100,delta=.4)
            self.assertIsNone(meter.window(.75)[1][1])

    def test_isolation_and_interruption(self):
        path,other=radio.ModulationPath(),radio.ModulationPath()
        b=next(continuous(tone(1000),1))
        radio.inspect(b,path=path)
        self.assertIsNone(other.tail)
        self.assertIsNotNone(path.tail)
        radio.inspect(bytes(len(b)),path=path)
        self.assertIsNone(path.tail)
        radio.inspect(b,path=path)
        feed=radio.AudioFeed()
        feed.rf_limit=0
        radio.inspect(b,feed,path)
        self.assertIsNone(path.tail)

    def test_trim_and_retention(self):
        meter=radio.ModulationMeter(dict(radio.DEFAULT_MOD,trim=2,hold=1))
        m=radio.inspect(next(continuous(tone(1000),1)))
        for j in range(5):
            m['mpx']['robust']=95 if j==0 else 80
            meter.observe(m,j*.25,False)
            self.assertEqual(meter.current['robust'],96.9 if j<4 else 81.6)
        self.assertEqual(meter.window(1)[-1][3],81.6)
        meter.observe(m,1.25,True)
        self.assertNotIn('robust',meter.current)
