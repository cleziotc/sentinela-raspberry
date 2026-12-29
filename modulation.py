"""Estimativas de modulação em blocos de 250 ms. Não gera alarmes."""
from collections import deque
import math
import numpy as np
from scipy import fft, signal

DEFAULT_MOD = dict(limit=100, us=75, hold=3, trim=0)
MOD_RATE = 512000
# Ramo mais largo que o da escuta para preservar as bandas laterais de FM.
_MOD_FIR = signal.firwin(73, 165000, fs=1024000).astype('f')
_MOD_N = MOD_RATE // 4
_MOD_HZ = fft.rfftfreq(_MOD_N,1/MOD_RATE)
# Corrigir a resposta da diferença de fase. Transição cossenoidal de 80 a 92 kHz.
_MOD_EQ = ((.5+.5*np.cos(np.pi*np.clip((_MOD_HZ-80000)/12000,0,1)))
           / np.sinc(_MOD_HZ/MOD_RATE)).astype('f')
_MOD_WIN = np.hanning(102400).astype('f')
_MOD_SCALE = 2 / (len(_MOD_WIN)*float(_MOD_WIN@_MOD_WIN))


def mod_settings(data):
    if (not isinstance(data,dict) or data.keys()!=DEFAULT_MOD.keys()
            or type(data['limit']) is not int or not 90<=data['limit']<=110
            or type(data['us']) is not int or data['us'] not in (50,75)
            or type(data['hold']) is not int or data['hold'] not in (1,3,5)
            or type(data['trim']) not in (int,float) or not -10<=data['trim']<=10
            or round(data['trim'],1)!=data['trim']):
        raise ValueError('Confira os parâmetros de modulação.')
    return dict(data)


def _injection(psd, hz, half_width, noise):
    mid, bins = hz//5, half_width//5
    band = psd[mid-bins:mid+bins+1]
    floor = float(noise)*len(band)
    power = float(band.sum())-floor
    # Percentual de desvio de uma senoide de mesma potência. Energia não prova dados.
    if power <= max(floor, 1.25e-7):
        return None
    return round(100*math.sqrt(2*power),3)


def modulation(mixed):
    wide = signal.oaconvolve(mixed,_MOD_FIR)[::2]
    z = wide[18:18+_MOD_N+1]
    phase = np.angle(z[1:]*z[:-1].conj())*(MOD_RATE/(2*np.pi*75000))
    bins = fft.rfft(phase)
    bins[0] = 0
    # Retirar bordas do filtro de canal e do bloco periódico.
    composite = fft.irfft(bins*_MOD_EQ)[512:-512]
    psd = abs(fft.rfft(composite[8192:8192+len(_MOD_WIN)]*_MOD_WIN))**2*_MOD_SCALE
    # Bins de 5 Hz. As três janelas RDS2 não se sobrepõem.
    def median_noise(a,b):
        return np.median(psd[a//5:b//5])/math.log(2)
    pilot = _injection(psd,19000,25,median_noise(18400,18800))
    rds = _injection(psd,57000,2250,median_noise(60000,62000))
    n1,n2 = median_noise(61500,63500),median_noise(78500,79900)
    streams = [_injection(psd,hz,2250,n1+(n2-n1)*ratio)
               for hz,ratio in [(66500,.25),(71250,.5),(76000,.8)]]
    # Dez janelas por bloco, preservando os cortes de borda de 1 ms.
    edges = np.arange(10)*(_MOD_N//10)
    edges[1:] -= 512
    pos = np.maximum.reduceat(composite,edges)
    neg = np.minimum.reduceat(composite,edges)
    return dict(positive=100*float(pos.max()), negative=100*float(neg.min()),
                peaks=list(zip((75*pos).tolist(),(75*neg).tolist())),
                injection=[pilot,rds,*streams])


def usable_mpx(m):
    return (m.get('mpx') is not None and m.get('floor') is not None and
            m.get('fading',1)<=.34 and m['rf']-m['floor']>=35 and
            abs(m.get('offset_hz',0))<=25000)


class ModulationMeter:
    def __init__(self, settings=None):
        self.settings = mod_settings(DEFAULT_MOD if settings is None else settings)
        self.series = deque(maxlen=240)
        self.clear()

    def clear(self, reason='Aguardando sinal'):
        self.current = dict(quality=reason)
        self.frames = deque(maxlen=3)
        self.hold = deque(maxlen=self.settings['hold']*4)

    def observe(self, m, tick, low):
        raw = m.get('mpx')
        if low:
            self.clear('RF baixa')
        elif not raw or m.get('floor') is None:
            self.clear('Sem medição')
        elif not usable_mpx(m):
            self.clear('Sinal instável')
        else:
            factor = 1+self.settings['trim']/100
            pos,neg = raw['positive']*factor,raw['negative']*factor
            total = round(max(pos,-neg),1)
            if self.series and tick-self.series[-1][0]>.6:
                self.hold.clear()
                self.frames.clear()
            if 'fast' in m:
                self.frames.append((round(tick*1000),m['fast']))
            self.hold.append((tick,total))
            peak = max(v for at,v in self.hold if tick-at < self.settings['hold'])
            confidence = 'Alta' if m['rf']-m['floor']>=45 and m['fading']<.2 and m['clip']==0 else 'Moderada'
            self.current = dict(total=total,positive=round(.75*pos,1),negative=round(.75*neg,1),
                                peak=peak, quality=confidence,
                                injection=[round(v*factor,1) if v is not None else None
                                           for v in raw['injection']])
        self.series.append((tick,self.current.get('total'),self.current.get('injection')))

    def window(self, now):
        return [[round(now-at,3),v,sub] for at,v,sub in self.series if 0<=now-at<60]
