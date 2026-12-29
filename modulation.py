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
_MOD_GUARD = MOD_RATE//1000
_MOD_HZ = fft.rfftfreq(_MOD_N+2*_MOD_GUARD,1/MOD_RATE)
_MOD_CENTER = np.hanning(_MOD_N)
_MOD_CENTER = (_MOD_CENTER/_MOD_CENTER.sum()).astype('f')
# Duas estimativas sobrepostas para detectar uma mudança dentro de um bloco.
_MOD_CHECK = np.blackman(MOD_RATE*160//1000)
_MOD_CHECK = (_MOD_CHECK/_MOD_CHECK.sum()).astype('f')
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


class ModulationPath:
    """Apenas uma captura USB contínua. Nunca compartilhar entre sintonias."""
    def __init__(self):
        self.reset()

    def reset(self):
        self.tail = self.center = None


def _stat_peak(x):
    # P0,1 e P99,9 por trecho de 50 ms. Partição, sem ordenar o bloco todo.
    # A primeira janela depois de uma lacuna dispõe de apenas 48 ms.
    a = x.reshape(-1, x.shape[-1])
    at = (a.shape[1]-1)*.001
    i = int(at)
    q = np.partition(a, (i,i+1,-i-2,-i-1), axis=1)
    f = at-i
    low = float(((1-f)*q[:,i]+f*q[:,i+1]).min())
    high = float(((1-f)*q[:,-1-i]+f*q[:,-2-i]).max())
    return 100*max(abs(low),abs(high))


def modulation(mixed, path=None):
    # Sobrepor 2 ms e excluir 1 ms de cada extremidade após a filtragem.
    # Assim cada intervalo interno é medido exatamente uma vez, com atraso de 1 ms.
    tail = path.tail if path is not None else None
    pad = 4*_MOD_GUARD
    joined = np.empty(len(mixed)+pad,dtype=mixed.dtype)
    joined[:pad] = 0 if tail is None else tail
    joined[pad:] = mixed
    wide = signal.oaconvolve(joined,_MOD_FIR)[::2]
    z = wide[18:18+_MOD_N+2*_MOD_GUARD+1]
    phase = np.angle(z[1:]*z[:-1].conj())*(MOD_RATE/(2*np.pi*75000))
    # O peso de Hann atua só na estimativa do centro, nunca nos picos.
    inner = phase[_MOD_GUARD:-_MOD_GUARD]
    center = float(inner @ _MOD_CENTER)
    previous = path.center if path is not None else None
    step = previous is not None and abs(center-previous)*75000>450
    drift = float(inner[:len(_MOD_CHECK)] @ _MOD_CHECK)-float(inner[-len(_MOD_CHECK):] @ _MOD_CHECK)
    transition = step or abs(drift)*75000>600
    # Conteúdo subsônico também desloca a média. A variação afeta a
    # confiança, mas não comprova uma ressintonia nem uma perda de amostras.
    if path is not None:
        path.tail = mixed[-pad:].copy()
        path.center = center
    composite = fft.irfft(fft.rfft(phase-center)*_MOD_EQ)[_MOD_GUARD:-_MOD_GUARD]
    if step and tail is not None:
        # O primeiro milissegundo ainda pertence ao bloco anterior.
        composite[:_MOD_GUARD] += center-previous
    # Não há amostras válidas do receptor anterior no início de uma captura.
    first = 0 if tail is not None else 2*_MOD_GUARD
    blocks = composite.reshape(5,-1)
    robust = (_stat_peak(blocks) if not first else
              max(_stat_peak(blocks[0,first:]),_stat_peak(blocks[1:])))
    psd = abs(fft.rfft(composite[8192:8192+len(_MOD_WIN)]*_MOD_WIN))**2*_MOD_SCALE
    # Bins de 5 Hz. As três janelas RDS2 não se sobrepõem.
    def median_noise(a,b):
        return np.median(psd[a//5:b//5])/math.log(2)
    pilot = _injection(psd,19000,25,median_noise(18400,18800))
    rds = _injection(psd,57000,2250,median_noise(60000,62000))
    n1,n2 = median_noise(61500,63500),median_noise(78500,79900)
    streams = [_injection(psd,hz,2250,n1+(n2-n1)*ratio)
               for hz,ratio in [(66500,.25),(71250,.5),(76000,.8)]]
    edges = np.arange(10)*(_MOD_N//10)
    edges[0] = first
    pos = np.maximum.reduceat(composite,edges)
    neg = np.minimum.reduceat(composite,edges)
    return dict(positive=100*float(pos.max()), negative=100*float(neg.min()),
                robust=robust, transition=transition,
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
        self.quality_window = deque(maxlen=12)
        self.quality_reason = ''

    def _confidence(self, m):
        # Decisão por emissora, independente da retenção de picos e do navegador.
        # Cada bloco conta só uma vez, mesmo com vários critérios simultâneos.
        reasons = []
        if m['mpx'].get('transition'):
            reasons.append('variação do centro estimado da portadora')
        if m['rf']-m['floor'] < 45:
            reasons.append('margem de RF sobre o piso de ruído abaixo de 45 dB')
        if m['fading'] >= .2:
            reasons.append('variação da amplitude de RF')
        if m['clip'] > 0:
            reasons.append('amostras saturadas')
        self.quality_window.append(reasons)
        if len(self.quality_window) < self.quality_window.maxlen:
            return 'Avaliando', 'Coletando 3 segundos de medições válidas.'

        # Histerese em 12 blocos de 250 ms. Na faixa intermediária, manter
        # a última decisão e os motivos que a determinaram.
        affected = sum(bool(row) for row in self.quality_window)
        if affected >= 8:
            causes = dict.fromkeys(cause for row in self.quality_window for cause in row)
            self.quality_reason = 'Motivos da redução de confiança — '+', '.join(causes)+'.'
        elif affected <= 4:
            self.quality_reason = ''
        if self.quality_reason:
            return 'Moderada', self.quality_reason
        return 'Alta', 'Sem degradação persistente na janela de 3 segundos.'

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
                self.clear()
            if 'fast' in m:
                self.frames.append((round(tick*1000),m['fast']))
            self.hold.append((tick,total,round(raw['robust']*factor,1)))
            recent = [(v,r) for at,v,r in self.hold if tick-at < self.settings['hold']]
            peak = max(v for v,_ in recent)
            robust = max(r for _,r in recent)
            confidence, detail = self._confidence(m)
            self.current = dict(total=total,positive=round(.75*pos,1),negative=round(.75*neg,1),
                                peak=peak, robust=robust, quality=confidence, quality_detail=detail,
                                injection=[round(v*factor,1) if v is not None else None
                                           for v in raw['injection']])
        self.series.append((tick,self.current.get('total'),self.current.get('injection'),
                            self.current.get('robust')))

    def window(self, now):
        return [[round(now-at,3),v,sub,r] for at,v,sub,r in self.series if 0<=now-at<60]
