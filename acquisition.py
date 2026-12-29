"""Diagnóstico por sintonia. Nenhum acesso ao disco de dados no caminho de RF."""
import os
from pathlib import Path
import threading
import time


class Acquisition:
    """Uma instância por porta e geração. Leitura independente do estado dos alarmes."""

    def __init__(self, rate, block_size):
        self.rate = rate
        self.step = block_size / rate
        self.lock = threading.Lock()
        self.last = self.last_gap = self.cpu = self.baseline = None
        self.gaps = self.blocks = self.discarded = 0
        self.missing = 0
        self.connected = False
        self.reason = None
        self.ticks = os.sysconf('SC_CLK_TCK')

    def _cpu_time(self, pid, audio):
        # utime e stime do processo USB. O nome em parênteses pode conter espaços.
        try:
            fields = Path(f'/proc/{pid}/stat').read_text().rsplit(')', 1)[1].split()
            capture = (int(fields[11]) + int(fields[12])) / self.ticks
        except (OSError, IndexError, ValueError):
            return None
        return capture + time.thread_time() + (audio.cpu_seconds if audio else 0)

    def received(self, pid, audio):
        now = time.monotonic()
        # Um único produtor por geração. Não reter o lock durante a leitura do procfs.
        measure = self.baseline is None or now - self.baseline[0] >= 2
        if measure:
            total = self._cpu_time(pid, audio)
        with self.lock:
            if self.last is None:
                self.reason = None
            elif not self.connected:
                self.missing += self._gap(now)
            self.connected = True
            self.last = now
            self.blocks += 1
            if measure:
                if total is None or self.baseline is None:
                    self.cpu = None
                else:
                    start, previous = self.baseline
                    self.cpu = round(100 * max(0, total-previous) / (now-start), 1)
                self.baseline = None if total is None else (now, total)

    def interrupted(self, error):
        reason = str(error)
        if reason not in ('Atraso excessivo de aquisição', 'Fluxo I/Q interrompido',
                          'Sem receptor na porta vinculada', 'SDR sem dados'):
            reason = 'Falha na captura'
        with self.lock:
            if self.connected:
                self.gaps += 1
                self.last_gap = time.time()
                self.reason = reason
            elif self.last is None:
                self.reason = reason
            self.discarded += getattr(error, 'discarded_samples', 0)
            self.connected = False
            self.baseline = self.cpu = None

    def _gap(self, now):
        # Estimativa de cobertura entre o último bloco entregue e o primeiro da volta.
        return round(max(0, now - self.last - self.step) * self.rate)

    def snapshot(self):
        with self.lock:
            now = time.monotonic()
            missing = self.missing
            if not self.connected and self.last is not None:
                missing += self._gap(now)
            age = None if self.last is None else max(0, now-self.last)
            return dict(cpu=self.cpu if age is not None and age < 3 else None,
                        blocks=self.blocks, gaps=self.gaps, discarded=self.discarded,
                        missing=missing, last_gap=self.last_gap, reason=self.reason,
                        age=None if age is None else round(age, 2),
                        receiving=self.connected and age is not None and age < 3)
