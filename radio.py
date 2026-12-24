"""Uma cadeia de recepção contínua por dongle, em blocos de 250 ms."""
import math
from pathlib import Path
import sys
import usb_radio
import os
import queue
import select
import subprocess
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
POLE = math.exp(-1 / (75e-6 * RATE))
N = RATE // 5
WINDOW = np.hanning(N).astype('f')
SCALE = 2 / (N * float(np.sum(WINDOW**2)))


def db(power):
    return round(10 * math.log10(max(float(power), 1e-12)), 1)


def inspect(raw, audio=None):
    if len(raw) != 2 * BLOCK:
        raise ValueError("Bloco I/Q incompleto")
    u = np.frombuffer(raw, np.uint8)
    clip = np.mean((u == 0) | (u == 255))
    iq = ((u.astype('f') - 127.5) / 127.5).view(np.complex64)
    mixed = iq * MIX
    base = signal.upfirdn(FIR, mixed, down=4)
    if audio is not None and clip < .1:
        audio.offer(mixed, base)
    z = base[40:-40]
    mpx = np.angle(z[1:] * z[:-1].conj()) * (RATE / (2*np.pi*75000))
    mpx -= mpx.mean()
    a = signal.sosfilt(BAND, mpx)
    a = signal.lfilter([1-POLE], [1, -POLE], a)[4096:]
    # Densidade integrada por bin de 5 Hz. Referência de amplitude de 75 kHz.
    p = abs(np.fft.rfft(mpx[-N:] * WINDOW))**2 * SCALE
    pilot = p[3795:3806].sum()  # 19 kHz ± 25 Hz
    # Estimativa de energia excedente em 54,6–59,4 kHz. Não valida grupos RDS.
    floor = np.median(np.r_[p[10700:10850], p[11950:12100]]) / math.log(2)
    # Manter o sinal da diferença até a integração temporal (inclusive se negativa).
    rds = float(p[10920:11881].sum() - 961 * floor)
    return dict(rf=db(np.mean(abs(z)**2)), audio=db(np.mean(a*a)),
                pilot=db(pilot), rds=db(rds), rds_power=rds, rds_floor=db(961*floor),
                clip=round(100 * float(clip), 4))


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

    def pcm(self, first, tail, base):
        # Recalcular só as 25 amostras que dependem do bloco anterior.
        edge = len(self.tail)//4
        head = signal.upfirdn(FIR, np.concatenate((self.tail, first)), down=4)
        self.tail = tail
        z = np.concatenate(([self.last], head[edge:2*edge], base))
        self.last = z[-1]
        mpx = np.angle(z[1:] * z[:-1].conj()) * (RATE / (2*np.pi*75000))
        mono, self.zi = signal.sosfilt(self.filters, mpx, zi=self.zi)
        mono, self.deemph = signal.lfilter([1-POLE], [1, -POLE], mono, zi=self.deemph)
        return (np.clip(mono[::8], -1, 1)*32767).round().astype('<i2').tobytes()


class AudioFeed:
    """Um único filtro por sintonia, sob demanda. A captura nunca espera a rede."""
    def __init__(self):
        self.lock = threading.Lock()
        self.source = None
        self.listeners = set()

    def subscribe(self):
        with self.lock:
            if len(self.listeners) >= 4:
                return None
            if self.source is None:
                source = queue.Queue(3)
                threading.Thread(target=self._run, args=(source,), daemon=True).start()
                self.source = source
            listener = queue.Queue(4)
            self.listeners.add(listener)
            return listener

    def unsubscribe(self, listener):
        with self.lock:
            self.listeners.discard(listener)
            if not self.listeners:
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
        if self.source is not None:
            self._end(self.source)
            self.source = None
        for listener in self.listeners:
            self._end(listener)
        self.listeners.clear()

    def stop(self):
        with self.lock:
            self._stop()

    def offer(self, mixed, base):
        with self.lock:
            if self.source is None:
                return
            n = len(FIR)-1
            try:
                self.source.put_nowait((mixed[:n].copy(), mixed[-n:].copy(), base[n//4:BLOCK//4]))
            except queue.Full:
                self._stop()

    def _run(self, source):
        try:
            decoder = Mono()
            while (block := source.get()) is not None:
                packet = decoder.pcm(*block)
                with self.lock:
                    if source is not self.source:
                        return
                    for listener in tuple(self.listeners):
                        try:
                            listener.put_nowait(packet)
                        except queue.Full:
                            self.listeners.remove(listener)
                            self._end(listener)
                    if not self.listeners:
                        self._stop()
                        return
        finally:
            with self.lock:
                if source is self.source:
                    self._stop()


def read_block(fd):
    buf = bytearray()
    deadline = time.monotonic() + 2
    while len(buf) < BLOCK * 2:
        timeout = deadline - time.monotonic()
        if timeout <= 0 or not select.select([fd], [], [], timeout)[0]:
            raise TimeoutError('SDR sem dados')
        data = os.read(fd, BLOCK * 2 - len(buf))
        if not data:
            raise IOError('Fluxo I/Q interrompido')
        buf.extend(data)
    return buf


def command(preset):
    if not preset['enabled'] or not usb_radio.valid_port(preset['port']):
        raise ValueError('Receptor inativo ou sem porta USB')
    return [sys.executable, '-I', str(Path(usb_radio.__file__).resolve()), preset['port'],
            str(round(preset['mhz']*1e6)-RATE), str(FS),
            '0' if preset.get('agc') else str(preset['gain']), str(preset.get('ppm',0))]


def stream(preset, audio=None):
    with subprocess.Popen(command(preset), stdout=subprocess.PIPE, bufsize=0) as proc:
        try:
            fd = proc.stdout.fileno()
            for _ in range(2):
                read_block(fd)
            origin = time.monotonic()
            blocks = 0
            while True:
                raw = read_block(fd)
                blocks += 1
                if time.monotonic()-origin > blocks*STEP + 1.0:
                    raise TimeoutError('Atraso excessivo de aquisição')
                yield inspect(raw, audio)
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
