"""Vetores de bancada gerados independentemente do receptor."""
import json
import unittest

import numpy as np
from scipy import signal

import radio


def group(b, c, d, pi=0xb301,upper=False):
    out = []
    for word,offset in zip([pi,b,c,d],[252,408,848 if b&2048 and not upper else 360,436]):
        state = 0
        for shift in reversed(range(16)):
            bit = (word>>shift)&1
            out.append(bit)
            state = ((state<<1)&1023)^(0x1b9 if (state>>9)^bit else 0)
        out.extend(map(int,format(state^offset,'010b')))
    return out


def station(name=b'CLASSIC ', rt=b'Joinville - FM\r '):
    bits = []
    for i in range(4):
        bits += group(1024+320+16+i,0xe205 if not i else 0x0acd,
                      int.from_bytes(name[i*2:i*2+2],'big'))
    for i in range(len(rt)//4):
        bits += group(0x2540+i,int.from_bytes(rt[i*4:i*4+2],'big'),int.from_bytes(rt[i*4+2:i*4+4],'big'))
    return bits


def composite(bits,blocks=8,ppm=0,start=0,level=.038,carrier=57000):
    # Bifase com 16 amostras por bit, filtro cosseno e fase livre.
    n = blocks*64000
    count = int(n/256000*1187.5)+80
    symbols = 1.-2*(np.cumsum(np.resize(bits,count))%2)
    biphase = np.zeros(count*16)
    biphase[::16] = symbols
    biphase[8::16] = -symbols
    freq = np.fft.rfftfreq(len(biphase),1/19000)
    shaped = np.fft.irfft(np.fft.rfft(biphase)*np.where(freq<2375,np.cos(freq*np.pi/4750),0))
    t = (np.arange(n)+start)/256000*(1+ppm*1e-6)
    data = np.interp(t*19000,np.arange(len(shaped)),shaped)
    if carrier!=57000:
        return (level*6*data*np.cos(2*np.pi*carrier*t+.29)).astype('f').reshape(-1,64000)
    return (.54*np.sin(2*np.pi*850*t)+.085*np.sin(2*np.pi*19000*t)
            +.13*np.sin(2*np.pi*38000*t)*np.sin(2*np.pi*12700*t)
            +level*6*data*np.cos(2*np.pi*57000*t+.84)).astype('f').reshape(-1,64000)


def modulate(x):
    phase = np.arange(radio.BLOCK)*np.pi/2+np.cumsum(signal.resample_poly(x,4,1))*(2*np.pi*75000/radio.FS)
    iq = (29*np.exp(1j*phase)).astype('complex64').view('f')+127.5
    return (iq+np.random.default_rng(55).normal(0,.6,iq.size)).round().astype('u1').tobytes()


class Reception(unittest.TestCase):
    def test_iq_to_text(self):
        decoder = radio.RDSDecoder()
        path = radio.ModulationPath()
        for x in composite(station(),blocks=9,ppm=24,start=113):
            m = radio.inspect(modulate(x),path=path,decoder=decoder)
        s = m['_broadcast']
        self.assertTrue(s['sync'])
        self.assertEqual(s['info']['ps'],'CLASSIC')
        self.assertEqual(s['info']['rt'],'Joinville - FM')
        self.assertEqual(s['info']['af'],[88.,88.5])
        self.assertGreater(s['blocks'],80)
        self.assertLessEqual(s['errors'],1)
        json.dumps(s,allow_nan=False)

    def test_clock_and_phase(self):
        for i,ppm in enumerate((-75,0,60)):
            decoder = radio.RDSDecoder()
            for x in composite(station(),blocks=16,ppm=ppm,start=71*i):
                s = decoder.feed(x[:-56])
            self.assertEqual(s['info']['ps'],'CLASSIC')
            self.assertEqual(s['info']['rt'],'Joinville - FM')
            self.assertLessEqual(s['errors'],1)

    def test_no_data_and_loss(self):
        d = radio.RDSDecoder()
        for i in range(12):
            self.assertFalse(radio.inspect(radio.synthetic(),decoder=d)['_broadcast']['sync'])
        d.reset()
        d.bits_in(station(),1)
        self.assertTrue(d.snapshot(1)['sync'])
        d.bits_in([0]*260,2)
        s = d.snapshot(2)
        self.assertFalse(s['sync'])
        self.assertEqual(s['info'],{})
        self.assertGreaterEqual(s['errors'],5)
        self.assertEqual(s['history'][0][2],'rt')
        d.bits_in(station(name=b'OUTRA FM'),3)
        self.assertEqual(d.snapshot(3)['info']['ps'],'OUTRA FM')
        self.assertEqual(d.snapshot(64)['blocks'],0)
        d.reset()
        self.assertEqual(d.snapshot(65)['history'],[])

    def test_both_rt_formats_and_text_change(self):
        d = radio.RDSDecoder()
        long = b'ABCDEFGHIJKLMNOPQRSTUVWXYZ012345'*2
        d.bits_in(station(rt=long),1)
        s = d.snapshot(1)
        self.assertEqual(s['info']['rt'],long.decode())
        self.assertEqual(s['info']['pty'],10)
        self.assertTrue(s['info']['tp'] and s['info']['ta'])
        d.bits_in(station(rt=long),2)
        self.assertEqual(len(d.snapshot(2)['history']),2)
        d.bits_in(group(0x2010,0x4e6f,0x7661),3)
        self.assertNotIn('rt',d.snapshot(3)['info'])
        d.bits_in(group(0x2011,0x20e6,0x0d20),3)
        self.assertEqual(d.snapshot(3)['info']['rt'],'Nova Õ')
        for i in range(16):
            d.bits_in(group(0x2800+i,0xb301,0x41f0),4)
        self.assertEqual(d.snapshot(4)['info']['rt'],'Aã'*16)
        self.assertEqual(d.snapshot(4)['info']['format'],'2B')
        d.bits_in(group(0x0800,0xb302,0x4141,0xb302),5)
        self.assertNotIn('ps',d.snapshot(5)['info'])
        self.assertNotIn('rt',d.snapshot(5)['info'])

    def test_crc_and_statistics(self):
        d = radio.RDSDecoder()
        d.bits_in(station(),1)
        bad = group(0x2010,0x4141,0x0d00)
        bad[83] ^= 1
        d.bits_in(bad,2)
        s = d.snapshot(2)
        self.assertEqual(s['info']['rt'],'Joinville - FM')
        self.assertEqual((s['blocks'],s['errors']),(36,1))
        self.assertEqual(s['groups'],{'0A':4,'2A':4})
        self.assertEqual(s['trend'][-1],97.2)

    def test_clock_and_additional_fields(self):
        d = radio.RDSDecoder()
        # 01/01/2000 às 02h05 UTC. Hora local no dia anterior.
        d.bits_in(group(0x4001,(51544<<1)&65535,2<<12|5<<6|32|6),1)
        self.assertEqual(d.snapshot(1)['info']['ct'],'31/12/1999 23:05 UTC−03:00')
        d.bits_in(group(0x0800,0xb301,0x434c),2)
        d.bits_in(group(0x1000,0xa2,0),2)
        d.bits_in(group(0xa000,0x504f,0x5020)+group(0xa001,0x2020,0x2020),2)
        d.bits_in(group(0xf000,0x466d,0x0d00),2)
        d.bits_in(station(rt=b'Ana - Sol\r  ')+group(0x3016,0,0x4bd7)+
                  group(0xb008,0x8004,1<<11|6<<5|2),2)
        s = d.snapshot(2)['info']
        self.assertEqual((s['ptyn'],s['lps'],s['ecc']),('POP','Fm','A2'))
        self.assertEqual((s['artist'],s['title']),('Ana','Sol'))

    def test_repeated_segments_and_partial_loss(self):
        d = radio.RDSDecoder()
        bits = station()
        for n in range(4):
            d.bits_in(bits[104*n:104*(n+1)]*2,1)
        self.assertEqual(d.snapshot(1)['info']['ps'],'CLASSIC')
        other = station(b'OUTRA FM')
        d.bits_in(other[:104]+other[208:416],2)
        self.assertEqual(d.snapshot(2)['info']['ps'],'CLASSIC')
        d.bits_in(other,3)
        self.assertEqual(d.snapshot(3)['info']['ps'],'OUTRA FM')
