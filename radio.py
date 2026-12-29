"""Uma cadeia de recepção contínua por dongle, em blocos de 250 ms."""
from collections import deque
import base64
import math
from pathlib import Path
import sys
import usb_radio
from acquisition import Acquisition
from rds import RDSDecoder
from rds2 import BroadcastDecoder
from modulation import DEFAULT_MOD, ModulationMeter, ModulationPath, mod_settings, modulation, usable_mpx
import os
import queue
import select
import subprocess
import struct
import threading
import time

import numpy as np
from scipy import signal

# Ganhos anunciados pelos dois R820T da bancada. O rtl_sdr reserva 0 para AGC.
GAINS = (0.9,1.4,2.7,3.7,7.7,8.7,12.5,14.4,15.7,16.6,19.7,20.7,22.9,
         25.4,28.0,29.7,32.8,33.8,36.4,37.2,38.6,40.2,42.1,43.4,43.9,44.5,48.0,49.6)
WINDOWS = (0.25,0.5,1,2,3)
FS = 1_024_000
RATE = FS // 4
BLOCK = FS // 4
STEP = BLOCK / FS
MIX = np.tile(np.array([1, -1j, -1, 1j], dtype=np.complex64), BLOCK // 4)
FIR = signal.firwin(101, 100000, fs=FS).astype('f')
BAND = signal.butter(6, [60, 15000], 'bandpass', fs=RATE, output='sos')
POLES = {us: math.exp(-1 / (us*1e-6 * RATE)) for us in (50,75)}
POLE = POLES[75]
N = RATE // 5
WINDOW = np.hanning(N).astype('f')
SCALE = 2 / (N * float(np.sum(WINDOW**2)))


def db(power):
    return round(10 * math.log10(max(float(power), 1e-12)), 1)


# 1024 amostras a 1,024 MS/s. Integração equivalente a 1 kHz por bin.
_DIAG_N = 1024
_HANN = np.hanning(_DIAG_N).astype('f')
_BINS = np.fft.fftfreq(_DIAG_N, 1/FS)
_GUARD = ((abs(_BINS) > 18000) & (abs(_BINS) < 420000)
          & (abs(_BINS - RATE) > 120000))
_NOISE_SCALE = float(_DIAG_N * np.sum(_HANN**2) * -math.log(.75))


def spectral_floor(iq):
    """Quartil inferior das potências fora do canal, normalizado para ruído branco."""
    blocks = iq.reshape(-1, _DIAG_N)[::32]
    spectrum = np.fft.fft(blocks * _HANN, axis=1)[:, _GUARD]
    power = (abs(spectrum)**2).ravel()
    q = power.size//4
    power.partition(q)
    return db(power[q] / _NOISE_SCALE)


class CarrierEstimate:
    """Deslocamento relativo da portadora, sem realimentar a sintonia ou os alarmes."""
    def __init__(self):
        self.window = deque(maxlen=30)
        self.samples = []
        self.last = None
        self.current = dict(status='waiting', seconds=0)

    def suspend(self, status):
        self.window.clear()
        self.samples.clear()
        self.current = dict(status=status, seconds=0)

    def observe(self, m, preset, tick, low):
        hz = m.get('offset_hz')
        floor = m.get('floor')
        # A referência do piso é 1 kHz. Aproximar a potência de ruído em 200 kHz.
        if low:
            self.suspend('low')
        elif (hz is None or floor is None or not math.isfinite(hz) or abs(hz)>25000
              or m['rf']-floor < 35 or m.get('fading',1) > .34):
            self.suspend('weak')
        else:
            self.samples.append(hz)
            if len(self.samples)==round(1/STEP):
                self.window.append(sum(self.samples)/len(self.samples))
                self.samples.clear()
                self.current = dict(status='waiting', seconds=len(self.window))
                if len(self.window)==self.window.maxlen:
                    mean = sum(self.window)/len(self.window)
                    scatter = math.sqrt(sum((x-mean)**2 for x in self.window)/len(self.window))
                    if scatter>180:
                        self.current = dict(status='unstable',seconds=30)
                    else:
                        self.current = dict(status='stable' if scatter<=50 else 'moderate',
                                            seconds=30, hz=round(mean,1),
                                            ppm=round(mean/preset['mhz'],3), spread=round(scatter,1))
                        self.last = (tick, self.current['ppm'])
        return self.current

    def snapshot(self, tick, floor):
        out = dict(self.current, floor=floor)
        if 'ppm' not in out and self.last and 0<=tick-self.last[0]<=300:
            out.update(previous_ppm=self.last[1], age=round(tick-self.last[0]))
        return out


def _rf_input(raw):
    if len(raw) != 2 * BLOCK:
        raise ValueError("Bloco I/Q incompleto")
    u = np.frombuffer(raw, np.uint8)
    clip = np.mean((u == 0) | (u == 255))
    iq = ((u.astype('f') - 127.5) / 127.5).view(np.complex64)
    mixed = iq * MIX
    base = signal.upfirdn(FIR, mixed, down=4)
    return iq, mixed, base, clip


def _demodulate(z):
    """MPX normalizado a 75 kHz, sem o deslocamento médio da portadora."""
    mpx = np.angle(z[1:] * z[:-1].conj()) * (RATE / (2*np.pi*75000))
    center = mpx.mean()
    mpx -= center
    return mpx, float(center)*75000


def _audio_level(mpx, us=75, windows=None):
    pole = POLES[us]
    a = signal.sosfilt(BAND, mpx)
    a = signal.lfilter([1-pole], [1, -pole], a)[4096:]
    power = a*a
    if windows is not None:
        windows.extend(_vu(power,4096+28))
    return db(np.mean(power))


def _vu(power, discarded):
    # Mesmo nível e filtro do painel, mantendo a referência temporal do bloco.
    edges = np.arange(10)*(RATE//40)
    edges[1:] -= discarded
    means = np.add.reduceat(power,edges) / np.diff(np.append(edges,len(power)))
    return np.round(10*np.log10(np.maximum(means,1e-12)),1).tolist()


def inspect(raw, audio=None, path=None, trim=0, decoder=None):
    iq, mixed, base, clip = _rf_input(raw)
    z = base[40:-40]
    mpx, offset = _demodulate(z)
    envelope = abs(z)
    fading = float(envelope.std() / max(float(envelope.mean()),1e-12))
    power = envelope**2
    audio_vu = []
    result = dict(rf=db(np.mean(power)), offset_hz=offset,
                floor=spectral_floor(iq) if clip<.1 else None, fading=fading,
                mpx=None,
                audio=_audio_level(mpx, audio.us if audio else 75, audio_vu), clip=round(100*float(clip), 4),
                **_multiplex_levels(mpx))
    # Reiniciar a sobreposição antes de anexar blocos sem RF confiável.
    valid = False
    if clip<.001:
        limit = audio.rf_limit if audio is not None else -85
        valid = (result['rf']>=limit and result['rf']-result['floor']>=35
                 and fading<=.34 and abs(offset)<=25000)
        result['mpx'] = modulation(mixed,path if valid else None,
                                   audio.trim if audio is not None else trim)
    if path is not None and not valid:
        path.reset()
    if result['mpx']:
        peaks = result['mpx'].pop('peaks')
        result['fast'] = [[a,r,round(p,3),round(n,3)]
                          for a,r,(p,n) in zip(audio_vu,_vu(power,28),peaks)]
    if decoder is not None:
        # O CRC decide a validade dos dados, independentemente do limiar de injeção.
        if clip<.1 and result['rf']>=(audio.rf_limit if audio is not None else -85):
            try:
                result['_broadcast'] = decoder.feed(mpx)
            except Exception as exc:
                decoder.reset()
                print('RDS indisponível ·',type(exc).__name__,flush=True)
        else:
            decoder.reset()
    if audio is not None and clip < .001:
        audio.offer(mixed, base, result)
    return result


def _multiplex_levels(mpx):
    # Densidade integrada por bin de 5 Hz. Referência de amplitude de 75 kHz.
    p = abs(np.fft.rfft(mpx[-N:] * WINDOW))**2 * SCALE
    pilot = p[3795:3806].sum()  # 19 kHz ± 25 Hz
    # Estimativa de energia excedente em 54,6–59,4 kHz. Não valida grupos RDS.
    floor = np.median(np.r_[p[10700:10850], p[11950:12100]]) / math.log(2)
    # Manter o sinal da diferença até a integração temporal (inclusive se negativa).
    rds = float(p[10920:11881].sum() - 961 * floor)
    return dict(pilot=db(pilot), rds=db(rds), rds_power=rds, rds_floor=db(961*floor))


class Mono:
    """Ramo contínuo da escuta. A medição descarta bordas a cada 250 ms."""
    # L+R com rejeição do piloto, da subportadora estéreo e do RDS.
    filters = np.vstack((signal.butter(2, 40, 'highpass', fs=RATE, output='sos'),
                         signal.iirdesign(15000, 17000, .1, 70, fs=RATE, output='sos')))

    def __init__(self):
        self.tail = np.zeros(len(FIR)-1, dtype=np.complex64)
        self.last = np.complex64(0j)
        self.zi = np.zeros((len(self.filters), 2))
        self.deemph = np.zeros(1)

    def pcm(self, first, tail, base, us=75):
        pole = POLES[us]
        # Recalcular só as 25 amostras que dependem do bloco anterior.
        edge = len(self.tail)//4
        head = signal.upfirdn(FIR, np.concatenate((self.tail, first)), down=4)
        self.tail = tail
        z = np.concatenate(([self.last], head[edge:2*edge], base))
        self.last = z[-1]
        mpx = np.angle(z[1:] * z[:-1].conj()) * (RATE / (2*np.pi*75000))
        self.mpx = mpx
        mono, self.zi = signal.sosfilt(self.filters, mpx, zi=self.zi)
        mono, self.deemph = signal.lfilter([1-pole], [1, -pole], mono, zi=self.deemph)
        return (np.clip(mono[::8], -1, 1)*32767).round().astype('<i2').tobytes()


# FM41: assinatura, máscara de estéreo, sequência, 10 leituras (L+R, RF, +kHz, −kHz)
# e 5 injeções. Seguem 8000 amostras M e 8000 S em PCM s16le a 32 kHz.
FRAME = struct.Struct('<4sHH45f')


class Stereo:
    """Recuperação síncrona do piloto em janelas de 5 ms, durante escuta ou análise L/R."""
    size = RATE//200
    window = np.hanning(size)
    ref = (2j*window/window.sum()) * np.exp(-2j*np.pi*19000*np.arange(size)/RATE)
    phase38 = np.tile(2*np.pi*38000*np.arange(256)/RATE, RATE//4//256)
    centers = (np.arange(50)+.5)*size-.5
    positions = np.arange(RATE//4)
    fade = np.linspace(0,1,96)

    def __init__(self):
        self.zi = np.zeros((len(Mono.filters), 2))
        self.deemph = np.zeros(1)
        self.locked = False
        self.last = None

    def side(self, mpx, us, good):
        if not good:
            self.__init__()
            return 0, bytes(16000)
        # Um piloto senoidal fornece a fase de referência de sin(2φ).
        pilot = (mpx.reshape(50,self.size)*self.ref).sum(axis=1)
        phase = np.unwrap(np.angle(pilot))
        slope = np.diff(phase)
        level = abs(pilot).reshape(10,5)
        angles = phase.reshape(10,5)
        # Margem para erro do relógio. Rejeitar energia sem coerência de fase.
        valid = ((level.min(axis=1)>.035) & (level.max(axis=1)<.16) &
                 (np.ptp(angles,axis=1)<.55) &
                 (abs(np.diff(angles,axis=1)).max(axis=1)<.22))
        valid[1:] &= abs(slope[4::5])<.22
        if self.last is not None:
            valid[0] &= abs(np.angle(pilot[0]*self.last.conjugate()))<.22
        self.last = pilot[-1]
        # Corrigir a fase dentro do bloco, inclusive com desvio do cristal.
        tracked = np.interp(self.positions,self.centers,phase)
        diff = 2*mpx*np.sin(self.phase38 + 2*tracked)
        diff, self.zi = signal.sosfilt(Mono.filters,diff,zi=self.zi)
        pole = POLES[us]
        diff, self.deemph = signal.lfilter([1-pole],[1,-pole],diff,zi=self.deemph)
        sub = diff[::8].reshape(10,800)
        mask = 0
        for j,ok in enumerate(valid):
            if not ok:
                sub[j].fill(0)
            else:
                mask |= 1 << j
                if not self.locked:
                    sub[j,:96] *= self.fade
                if j<9 and not valid[j+1]:
                    sub[j,-96:] *= self.fade[::-1]
            self.locked = bool(ok)
        return mask, (np.clip(sub,-1,1)*32767).round().astype('<i2').tobytes()

    def frame(self, mpx, mono, us, m, rf_limit):
        good = m['rf']>=rf_limit and usable_mpx(m)
        mask,side = self.side(mpx,us,good)
        samples = [v for a,r,p,n in m['fast'] for v in
                   (a,r,p if good else math.nan,n if good else math.nan)]
        injections = [v if good and v is not None else -1 for v in m['mpx']['injection']]
        return FRAME.pack(b'FM41',mask,m['serial'],*samples,*injections)+mono+side


class ClipRing:
    """Um índice por bloco de 250 ms. O índice avança antes da medição do alarme."""
    def __init__(self, rule, delay, submit):
        self.rule, self.submit = rule, submit
        self.lock = threading.Lock()
        self.seq = 0
        self.pending = {}
        self.resize(delay)

    def resize(self, delay):
        with self.lock:
            # Incluir o disparo mais longo e espaço para juntar janelas sobrepostas.
            size = int((max(delay, self.rule['after']*2+self.rule['before'])+
                        self.rule['before']+5)/STEP)
            self.blocks = deque(getattr(self,'blocks',()), maxlen=size)

    def advance(self):
        with self.lock:
            self.seq += 1
            return self.seq

    def accept(self, seq, packet):
        with self.lock:
            if seq <= getattr(self,'cut',0):
                return
            self.blocks.append((seq,packet))
            for ident, job in list(self.pending.items()):
                if seq >= job['due']:
                    self._finish(ident)

    def gap(self):
        with self.lock:
            for ident in list(self.pending):
                self._finish(ident)
            self.blocks.clear()
            self.cut = self.seq

    def mark(self, meta, age, lost=False):
        # age em blocos desde a primeira leitura, inclusive. A perda vem após o último bloco.
        with self.lock:
            ident = meta['ident']
            before = self.rule['before']*4
            after = self.rule['after']*4
            at = self.seq-age+1
            lo, hi = at-before, at+after-1
            old = self.pending.get(ident)
            if old:
                if meta['phase']=='end' and old['hi']>=lo:
                    lo = old['lo']
                    meta = dict(old['meta'],phase='both')
                else:
                    self._finish(ident)
            # O retorno exige dois segundos de confirmação. Aguardar só enquanto
            # ainda pode chegar um retorno com sobreposição.
            due = hi+(before+8 if meta['phase']=='start' else 0)
            self.pending[ident] = dict(lo=lo,hi=hi,due=due,meta=meta)
            if lost or (self.blocks and self.blocks[-1][0]>=due):
                self._finish(ident)

    def _finish(self, ident):
        job = self.pending.pop(ident)
        packets = [packet for seq,packet in self.blocks if job['lo']<=seq<=job['hi']]
        if packets:
            meta = dict(job['meta'],partial=len(packets)<job['hi']-job['lo']+1,
                        seconds=len(packets)*STEP)
            self.submit(meta, packets)


def stereo_peaks(framed):
    if FRAME.unpack_from(framed)[1]!=1023:
        return None
    mid,side = np.frombuffer(framed,'<i2',offset=FRAME.size).astype('f').reshape(2,-1)/32768
    return [round(20*math.log10(max(float(abs(x).max()),1e-5)),1) for x in (mid+side,mid-side)]


def stereo_analysis(framed):
    """Resumo do PCM anterior ao volume e à seleção de escuta. Janela de 250 ms."""
    _,mask,serial = FRAME.unpack_from(framed)[:3]
    if mask!=1023:
        return dict(serial=serial,locked=False)
    mid,side = np.frombuffer(framed,'<i2',offset=FRAME.size).astype('f').reshape(2,-1)/32768
    left,right = mid+side,mid-side
    # As potências usam todas as amostras. O desenho é reduzido só depois.
    l2,r2 = (float(np.mean(x*x)) for x in (left,right))
    loud = min(l2,r2)>=1e-6
    rho = float(np.mean(left*right))/math.sqrt(l2*r2) if loud else None
    total = (l2+r2)/2
    mono = min(1,float(np.mean(mid*mid))/total) if total>=1e-6 else None
    peak = [db(float(abs(x).max())**2) for x in (left,right,mid,side)]
    # Extremos reais de cada trecho de 5 ms. Cada ponto contém Lmin,Lmax,Rmin,Rmax.
    wave = np.stack([left,right]).reshape(2,50,160)
    limits = np.stack([wave.min(axis=2),wave.max(axis=2)],axis=-1).transpose(1,0,2)
    # Vinte traços curtos com deslocamento alternado para evitar batimento visual.
    pos = np.arange(20)*400
    pos += (pos//400*137)%352
    points = np.stack([side,mid],axis=1)[pos[:,None]+np.arange(48)]
    def encode(x,scale):
        return base64.b64encode(np.rint(x*scale).clip(-127,127).astype('i1').tobytes()).decode('ascii')
    return dict(serial=serial,locked=True,peaks=peak,
                rho=round(max(-1,min(1,rho)),4) if loud else None,
                balance=db(r2/l2) if loud else None,
                mono=db(mono) if mono is not None else None,
                wave=encode(limits,63),scope=encode(points,127))


class AudioFeed:
    """Um único filtro por sintonia, sob demanda. A captura nunca espera a rede."""
    def __init__(self):
        self.lock = threading.Lock()
        self.source = None
        self.listeners = set()
        self.us = 75
        self.rf_limit = -85
        self.trim = 0
        self.serial = 0
        self.cpu_seconds = 0.0
        self.recorder = None
        self.meter_until = 0
        self.stereo_until = 0
        self.stereo_rows = deque(maxlen=12)
        self.lr = None

    def request_stereo(self, after):
        # Uma janela curta cobre atrasos da rede e mantém a captura independente dos clientes.
        with self.lock:
            now = time.monotonic()
            self.stereo_until = self.meter_until = now+1.5
            rows = [r for r in self.stereo_rows if r['us']==self.us and now-r['id']/1e6<3]
            if not rows or now-rows[-1]['id']/1e6>.6:
                return None
            return dict(last=rows[-1]['id'],rows=[r for r in rows if r['id']>after])

    def request_levels(self):
        # Aproveitar o decodificador compartilhado, sem abrir uma conexão de escuta.
        with self.lock:
            now = time.monotonic()
            self.meter_until = now+1.5
            if self.lr and now-self.lr[0]<.6 and self.lr[1]==self.us:
                return self.lr[2]

    def record(self, ring):
        with self.lock:
            self.recorder = ring
            if ring is None and not self.listeners:
                self._stop()

    def _start(self):
        source = queue.Queue(4)
        threading.Thread(target=self._run, args=(source,), daemon=True).start()
        self.source = source

    def subscribe(self, sync=False):
        with self.lock:
            if len(self.listeners) >= 4:
                return None
            if self.source is None:
                self._start()
            listener = queue.Queue(4)
            listener.sync = sync
            self.listeners.add(listener)
            return listener

    def unsubscribe(self, listener):
        with self.lock:
            self.listeners.discard(listener)
            if not self.listeners and not self.recorder:
                self._stop()

    @staticmethod
    def _end(q):
        while True:
            try:
                q.get_nowait()
            except queue.Empty:
                q.put_nowait(None)
                return

    def _stop(self):
        self.stereo_rows.clear()
        self.lr = None
        if self.source is not None:
            self._end(self.source)
            self.source = None
        for listener in self.listeners:
            self._end(listener)
        self.listeners.clear()

    def stop(self):
        with self.lock:
            self._stop()

    def offer(self, mixed, base, readings):
        with self.lock:
            ring = self.recorder
            measuring = time.monotonic()<self.meter_until
            if self.source is None:
                if not ring and not measuring:
                    return
                self._start()
            seq = ring.advance() if ring else 0
            n = len(FIR)-1
            try:
                sync = measuring or any(q.sync for q in self.listeners)
                if sync:
                    self.serial = (self.serial+1) & 65535
                    readings['serial'] = self.serial
                self.source.put_nowait((mixed[:n].copy(), mixed[-n:].copy(), base[n//4:BLOCK//4],
                                        ring, seq, self.us, readings if sync else None))
            except queue.Full:
                self._stop()
                if ring:
                    ring.gap()
                    print('Gravação parcial · fila de áudio cheia',flush=True)

    def _run(self, source):
        try:
            decoder = Mono()
            stereo = None
            stereo_error = False
            while (block := source.get()) is not None:
                begin = time.thread_time()
                ring,seq,us,readings = block[3:]
                packet = decoder.pcm(*block[:3], us=us)
                framed = None
                if readings is not None:
                    try:
                        if stereo is None:
                            stereo = Stereo()
                        framed = stereo.frame(decoder.mpx, packet, us, readings, self.rf_limit)
                        stereo_error = False
                    except Exception as exc:
                        # Isolar falhas do ramo estéreo das gravações e da escuta mono.
                        if not stereo_error:
                            print('Escuta estéreo · usando mono ·',type(exc).__name__,str(exc)[:160],flush=True)
                        stereo_error = True
                        stereo = None
                        framed = FRAME.pack(b'FM41',0,readings['serial'],
                            *(x for a,r,_,_ in readings['fast'] for x in (a,r,math.nan,math.nan)),*([-1.]*5))+packet+bytes(16000)
                else:
                    stereo = None
                analysis = None
                if framed and time.monotonic()<self.stereo_until:
                    try:
                        analysis = stereo_analysis(framed)
                        analysis.update(id=time.monotonic_ns()//1000,us=us)
                    except Exception as exc:
                        # A escuta, as gravações e os alertas independem deste instrumento.
                        print('Análise estéreo indisponível ·',type(exc).__name__,flush=True)
                levels = stereo_peaks(framed) if framed and time.monotonic()<self.meter_until else None
                elapsed = time.thread_time() - begin
                with self.lock:
                    if source is not self.source:
                        return
                    if analysis is not None:
                        if self.stereo_rows and (self.stereo_rows[-1]['us']!=us or
                                analysis['id']-self.stereo_rows[-1]['id']>600000):
                            self.stereo_rows.clear()
                        self.stereo_rows.append(analysis)
                    else:
                        self.stereo_rows.clear()
                    self.lr = (time.monotonic(),us,levels) if levels else None
                    self.cpu_seconds += elapsed
                    if ring and ring is self.recorder:
                        ring.accept(seq,packet)
                    for listener in tuple(self.listeners):
                        try:
                            if not listener.sync or framed is not None:
                                listener.put_nowait(framed if listener.sync else packet)
                        except queue.Full:
                            self.listeners.remove(listener)
                            self._end(listener)
                    if not self.listeners and not self.recorder and time.monotonic()>=self.meter_until:
                        self._stop()
                        return
        finally:
            with self.lock:
                if source is self.source:
                    self._stop()


def read_block(fd):
    buf = bytearray()
    deadline = time.monotonic() + 2
    try:
        while len(buf) < BLOCK * 2:
            timeout = deadline - time.monotonic()
            if timeout <= 0 or not select.select([fd], [], [], timeout)[0]:
                raise TimeoutError('SDR sem dados')
            data = os.read(fd, BLOCK * 2 - len(buf))
            if not data:
                raise IOError('Fluxo I/Q interrompido')
            buf.extend(data)
    except OSError as exc:
        exc.discarded_samples = len(buf)//2
        raise
    return buf


def command(preset):
    if not preset['enabled'] or not usb_radio.valid_port(preset['port']):
        raise ValueError('Receptor inativo ou sem porta USB')
    return [sys.executable, '-I', str(Path(usb_radio.__file__).resolve()), preset['port'],
            str(round(preset['mhz']*1e6)-RATE), str(FS),
            '0' if preset.get('agc') else str(preset['gain']), str(preset.get('ppm',0))]


def stream(preset, audio=None, acquisition=None):
    with subprocess.Popen(command(preset), stdout=subprocess.PIPE, bufsize=0) as proc:
        try:
            fd = proc.stdout.fileno()
            for _ in range(2):
                read_block(fd)
            path = ModulationPath()
            decoder = BroadcastDecoder(RDSDecoder)
            origin = last = time.monotonic()
            blocks = 0
            while True:
                raw = read_block(fd)
                blocks += 1
                if time.monotonic()-origin > blocks*STEP + 1.0:
                    error = TimeoutError('Atraso excessivo de aquisição')
                    error.discarded_samples = BLOCK
                    raise error
                now = time.monotonic()
                if now-last>.6:
                    path.reset()
                    decoder.reset()
                last = now
                metrics = inspect(raw, audio, path, decoder=decoder)
                if acquisition is not None:
                    acquisition.received(proc.pid, audio)
                yield metrics
        finally:
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=2)
                except subprocess.TimeoutExpired:
                    proc.kill()


def synthetic(mode='normal'):
    """Sinal FM para testes. Duas bandas laterais simulam energia perto de 57 kHz."""
    t = np.arange(BLOCK) / FS
    pilot = 0 if mode == 'mono' else .09 * np.sin(2*np.pi*19000*t)
    side = 0 if mode == 'no_rds' else .03*np.cos(2*np.pi*57000*t)*np.cos(2*np.pi*1188*t)
    tone = {'silence':0, 'low':.012}.get(mode,.5) * np.sin(2*np.pi*1000*t)
    phase = 2*np.pi*(RATE*t + 75000*np.cumsum(tone + pilot + side)/FS)
    z = (0 if mode == 'noise' else .25) * np.exp(1j*phase)
    u = z.astype(np.complex64).view('f') * 127.5 + 127.5
    u += np.random.default_rng(71).normal(size=u.shape)
    return np.clip(u, 0, 255).round().astype('u1').tobytes()


def encode_clip(packets):
    """LAME a 96 kbit/s se instalado. WAV PCM também funciona em atualizações sem APT."""
    import ctypes as ct
    raw = b''.join(packets)
    try:
        lib = ct.CDLL('libmp3lame.so.0')
        lib.lame_init.restype = ct.c_void_p
        handle = ct.c_void_p(lib.lame_init())
        if not handle:
            raise OSError()
        try:
            for name, value in [('num_channels',1),('in_samplerate',32000),
                                ('out_samplerate',32000),('brate',96),('quality',5)]:
                if getattr(lib,'lame_set_'+name)(handle,value)<0:
                    raise OSError()
            if lib.lame_init_params(handle)<0:
                raise OSError()
            samples = len(raw)//2
            buf = ct.create_string_buffer(2*samples+7200)
            n = lib.lame_encode_buffer(handle,raw,raw,samples,buf,len(buf))
            if n<0:
                raise OSError()
            tail = lib.lame_encode_flush(handle,ct.byref(buf,n),len(buf)-n)
            if tail<0:
                raise OSError()
            return 'mp3',buf[:n+tail]
        finally:
            lib.lame_close(handle)
    except (OSError,AttributeError):
        import io, wave
        output = io.BytesIO()
        with wave.open(output,'wb') as wav:
            wav.setparams((1,2,32000,0,'NONE',''))
            wav.writeframes(raw)
        return 'wav',output.getvalue()
