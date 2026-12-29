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

    def test_continuous_mpx_with_moving_average(self):
        # Portadora fixa, conteúdo subsônico, piloto e RDS de amplitudes conhecidas.
        def signal(t):
            return (69500*np.sin(2*np.pi*1000*t)+6750*np.sin(2*np.pi*19000*t)
                    +2250*np.sin(2*np.pi*57000*t)+425*np.sin(2*np.pi*2.55*t))
        meter=radio.ModulationMeter()
        path=radio.ModulationPath()
        stereo=radio.Stereo()
        changes=0
        for j,b in enumerate(continuous(signal,20)):
            m=radio.inspect(b,path=path)
            meter.observe(m,j*.25,False)
            if m['mpx']['transition']:
                changes+=1
            self.assertEqual(meter.current['quality'],'Avaliando' if j<11 else 'Alta')
            self.assertIsNotNone(path.tail)
            self.assertEqual(len(meter.hold),min(j+1,12))
            self.assertEqual(len(meter.frames),min(j+1,3))
            self.assertEqual(meter.frames[-1][1],m['fast'])
            self.assertEqual(meter.current['total'],
                             round(max(m['mpx']['positive'],-m['mpx']['negative']),1))
            frame=stereo.frame(np.zeros(radio.RATE//4),bytes(16000),75,dict(m,serial=j),-85)
            values=radio.FRAME.unpack_from(frame)
            np.testing.assert_allclose(np.reshape(values[3:43],(10,4)),m['fast'],atol=.001)
        self.assertGreater(changes,0)
        history=meter.window(4.75)
        self.assertEqual(len(history),20)
        for _,total,sub,robust in history:
            self.assertTrue(99<total<103)
            self.assertTrue(99<robust<103)
            np.testing.assert_allclose(sub[:2],[9,3],atol=.2)

    def test_carrier_step_and_return(self):
        for when,hz in [(.25,500),(.25,-1500),(.25,3000),(.375,3000)]:
            meter=radio.ModulationMeter()
            path=radio.ModulationPath()
            for j,b in enumerate(continuous(tone(1000),4,(when,hz))):
                m=radio.inspect(b,path=path)
                meter.observe(m,j*.25,False)
                if j==1:
                    self.assertTrue(m['mpx']['transition'])
                # Um salto dentro do bloco pode contribuir para o desvio observado.
                tolerance=2.6 if when==.375 and j in (1,2) else .5
                self.assertAlmostEqual(meter.current['total'],100,delta=tolerance)
            self.assertFalse(m['mpx']['transition'])
            self.assertTrue(all(r[1] is not None for r in meter.window(.75)))

    def test_real_loss_overrides_center_change(self):
        m=radio.inspect(next(continuous(tone(1000),1)))
        m['mpx']['transition']=True
        meter=radio.ModulationMeter()
        for invalid in [dict(m,fading=.5),dict(m,offset_hz=26000),dict(m,rf=-90)]:
            meter.observe(m,0,False)
            self.assertTrue(meter.frames)
            meter.observe(invalid,.25,invalid['rf']<-85)
            self.assertFalse(meter.frames)
            self.assertFalse(meter.hold)
            self.assertIsNone(meter.window(.25)[-1][1])
            frame=radio.Stereo().frame(np.zeros(radio.RATE//4),bytes(16000),75,
                                       dict(invalid,serial=9),-85)
            self.assertTrue(np.isnan(radio.FRAME.unpack_from(frame)[5]))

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
