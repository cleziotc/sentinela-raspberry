"""FM Sentinela • Raspberry Pi 5 • até quatro canais • Ethernet."""
import sys
from pathlib import Path
from restore import start_managed

if (__name__ == '__main__' and '--ethernet' in sys.argv and '--live' in sys.argv
        and Path(__file__).resolve().parent == Path('/opt/monitor-rf/current').resolve()):
    start_managed(Path(__file__).resolve().parent, Path('/var/lib/monitor-rf'))
    raise SystemExit

import argparse
from http.cookies import SimpleCookie, CookieError
import copy
from collections import deque
import contextlib
import tempfile
import datetime as dt
import hashlib
import hmac
import html
import queue
import secrets
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import ipaddress
import json
import os
import math
import shutil
import zlib
from pathlib import Path
import re
import sqlite3
import ssl
import subprocess
import threading
import time
import urllib.error
import urllib.request
from urllib.parse import parse_qsl
from zoneinfo import ZoneInfo

import radio
import usb_radio
import appliance

ROOT = Path(__file__).resolve().parent
BRASILIA = ZoneInfo('America/Sao_Paulo')
DEFAULT_DAILY_TIME = '08:00'


def brasilia_now():
    return dt.datetime.now(BRASILIA)


SILENCE = 'Possível silêncio em L+R'
SATURATION = 'Possível saturação do conversor'
LABELS = dict(audio='Áudio baixo', rf='RF baixa', pilot='Piloto baixo', rds='Energia RDS baixa')
RF_KEYS = {'enabled','port','name','mhz','gain','agc','ppm','window'}
RF_DEFAULTS = dict(agc=False, ppm=0, window=1)


def write_json(path, value):
    with tempfile.NamedTemporaryFile(mode='w', dir=path.parent, delete=False, encoding='utf8') as f:
        tmp = Path(f.name)
        try:
            json.dump(value, f, ensure_ascii=False, indent=2, allow_nan=False)
            f.flush()
            os.fsync(f.fileno())
            tmp.replace(path)
        finally:
            tmp.unlink(missing_ok=True)


def save_settings(files):
    """Grava a sintonia por último e desfaz gravações anteriores em caso de erro."""
    previous = {}
    try:
        for path,data in files:
            old = json.loads(path.read_text(encoding='utf8')) if path.exists() else None
            write_json(path,data)
            previous[path] = old
    except (OSError,ValueError):
        for path,old in reversed(previous.items()):
            if old is None:
                path.unlink(missing_ok=True)
            else:
                write_json(path,old)
        raise


def receiver(row):
    return {k:row[k] for k in RF_KEYS}


def tune(row):
    return (row['mhz'], row['ppm'], row['enabled'], row['port'], 0 if row['agc'] else row['gain'])


def overlay(rows, changes):
    if not isinstance(changes, list) or len(changes) != len(rows) or any(
            not isinstance(r,dict) or set(r) != RF_KEYS for r in changes):
        raise ValueError('Informe os ajustes de todos os canais.')
    return validate([dict(row, **c) for row,c in zip(rows, changes)])


MINIMUM = dict(audio=-65, rf=-85, pilot=-65, rds=-75)
MAXIMUM = dict(audio=0, rf=0, pilot=-10, rds=-15)


def validate(rows):
    if not isinstance(rows, list) or not 1 <= len(rows) <= 4:
        raise ValueError('Use de um a quatro canais')
    assigned = set()
    for p in rows:
        if not isinstance(p, dict):
            raise ValueError('Emissora inválida')
        for k, v in RF_DEFAULTS.items():
            p.setdefault(k, v)
        name, mhz = p.get('name'), p.get('mhz')
        if not isinstance(name,str) or not 1 <= len(name.strip()) <= 40 or not name.isprintable():
            raise ValueError('Nome inválido. Use de 1 a 40 caracteres.')
        p['name'] = name.strip()
        if (type(mhz) not in (float,int) or not 76 <= mhz <= 108
                or round(mhz,2) != mhz):
            raise ValueError('Use de 76 a 108 MHz, com até duas casas decimais.')
        if type(p['agc']) is not bool or type(p['ppm']) is not int or not -100 <= p['ppm'] <= 100:
            raise ValueError('Confira o AGC e a correção em ppm.')
        if type(p['window']) not in (float,int) or p['window'] not in radio.WINDOWS:
            raise ValueError('Janela de RDS inválida.')
        if type(p.get('enabled')) is not bool or not isinstance(p.get('port'), str):
            raise ValueError('Confira a ativação e a porta de cada canal.')
        if (p['enabled'] or p['port']) and not usb_radio.valid_port(p['port']):
            raise ValueError('Selecione uma porta USB física para cada emissora ativa.')
        if p['enabled']:
            if p['port'] in assigned:
                raise ValueError('Uma porta USB só pode atender uma emissora ativa.')
            assigned.add(p['port'])
        if type(p.get('gain')) not in (float, int) or not .9 <= p['gain'] <= 49.6:
            raise ValueError('Ganho inválido')
        for key in ['limits', 'delays']:
            if not isinstance(p.get(key), dict) or p[key].keys() != LABELS.keys():
                raise ValueError('Parâmetros incompletos')
        for k in LABELS:
            level, delay = p['limits'][k], p['delays'][k]
            if type(level) is not int or not MINIMUM[k] <= level <= MAXIMUM[k]:
                raise ValueError('Limite inválido')
            if type(delay) is not int or not 1 <= delay <= 300:
                raise ValueError('Tempo inválido')
    return rows


def stamp(epoch=None):
    return dt.datetime.fromtimestamp(time.time() if epoch is None else epoch, BRASILIA).strftime('%d/%m %H:%M:%S')


def unit(k):
    return 'dBFS' if k == 'rf' else 'dBr'


HDMI_PRIORITY = ('sdr', 'rf', 'audio', 'pilot', 'rds')
GREEN_SECONDS = 120
WHITE_SECONDS = 900


NAMES = dict(audio='Áudio',rf='RF',pilot='Piloto',rds='RDS estimado',sdr='Receptor')


def number(value):
    return f'{value:.1f}'.replace('.',',')


def station_title(p):
    freq = str(p['mhz']).replace('.',',')
    return f"{p['name']} · {freq} MHz"


def elapsed(row, now):
    stop = row['end'] if row['end'] is not None else now
    if row.get('pending'):
        stop = row['pending'][0]
    span = max(0,stop-row['start'])
    # O processamento de blocos de 250 ms pode oscilar alguns milissegundos.
    if row.get('timed'):
        span = round(span/radio.STEP)*radio.STEP
    return int(span)


def duration(seconds):
    return f'{seconds//3600:02d}:{seconds//60%60:02d}:{seconds%60:02d}'


class Notice(str):
    """Texto utilizável mesmo sem mídia. O desenho é feito na thread de envio."""
    def __new__(cls, body, graphic=None):
        item = super().__new__(cls,body)
        item.graphic = graphic
        return item


class Incidents:
    """Uma ocorrência por parâmetro. A tela pode reiniciar sem perder a contagem."""
    def __init__(self):
        self.rows = {}

    def begin(self, key, label, onset=None, trigger=None):
        row = self.rows.get(key)
        if row is None or row['end'] is not None:
            start, epoch = onset or (time.monotonic(), time.time())
            at = stamp(epoch)
            row = dict(key=key, event_id=secrets.token_hex(16), start=start,
                       epoch=epoch, timed=onset is not None, trigger=trigger,
                       at=at, since=at[-8:], end=None, until=None, pending=None)
            self.rows[key] = row
        # Uma mudança de gravidade mantém o início da mesma falha.
        row['label'] = label

    def finish(self, key):
        row = self.rows[key]
        tick, epoch = row['pending'] or (time.monotonic(), time.time())
        row.update(end=tick, returned=epoch, until=stamp(epoch)[-8:],
                   confirmed=time.monotonic(), pending=None)

    def visible(self, now):
        items = []
        for key, row in self.rows.items():
            end = row['end']
            if end is None:
                state, priority, stop = 'active', HDMI_PRIORITY.index(key), now
            else:
                age = now - row['confirmed']
                if age >= GREEN_SECONDS + WHITE_SECONDS:
                    continue
                state = 'recent' if age < GREEN_SECONDS else 'resolved'
                priority, stop = -end, end
            data = dict(key=key, label=row['label'], since=row['since'], until=row['until'],
                        seconds=elapsed(row, stop), state=state)
            items.append(((end is not None, priority), data))
        return [item for _, item in sorted(items, key=lambda pair: pair[0])]


class RDSGallery:
    """Quatro recepções distintas por emissora. A aquisição nunca espera pelo disco."""
    def __init__(self, config, live):
        self.path = config.with_suffix('.rds2.sqlite' if live else '.demo-rds2.sqlite') if config else None
        self.lock = threading.Lock()
        self.active = {}
        self.pending = deque()
        self.thread = None

    def bind(self, channel):
        key = (channel.slot,channel.p['name'],float(channel.p['mhz']))
        channel.gallery = self
        channel.gallery_key = key
        with self.lock:
            if self.active.get(key[0],(None,))[0]==key:
                return
            self.active[key[0]] = (key,(),False)
            if self.path and (self.thread or self.path.exists()):
                self._schedule(key,None)

    def get(self,key):
        with self.lock:
            station,entries,error = self.active[key[0]]
            return (entries,error) if key==station else ((),False)

    def receive(self,key,entry):
        with self.lock:
            station,entries,error = self.active[key[0]]
            if key!=station or any(meta['id']==entry[0]['id'] for meta,_,_ in entries):
                return
            if not self.path:
                self.active[key[0]] = (key,(entry,)+entries[:3],False)
            else:
                self._schedule(key,entry)

    def _schedule(self,key,entry):
        if len(self.pending)>=32:
            self.active[key[0]] = (key,self.active[key[0]][1],True)
            return
        self.pending.append((key,entry))
        if not self.thread:
            self.thread = threading.Thread(target=self._drain,daemon=True,name='galeria-rds2')
            self.thread.start()

    def _drain(self):
        while True:
            with self.lock:
                if not self.pending:
                    self.thread = None
                    return
                key,entry = self.pending.popleft()
            try:
                entries = self._store(key,entry)
            except (sqlite3.Error,OSError,ValueError,TypeError,KeyError) as exc:
                print('Galeria RDS2 indisponível ·',type(exc).__name__,flush=True)
                entries = None
            with self.lock:
                station,old,_ = self.active[key[0]]
                if station==key:
                    self.active[key[0]] = (key,old if entries is None else entries,entries is None)

    def _store(self,key,entry):
        station = json.dumps(key,ensure_ascii=False)
        with contextlib.closing(sqlite3.connect(self.path,timeout=2)) as db, db:
            db.execute("""CREATE TABLE IF NOT EXISTS gallery(
                seq INTEGER PRIMARY KEY, station TEXT NOT NULL, digest TEXT NOT NULL,
                meta TEXT NOT NULL, mime TEXT NOT NULL, picture BLOB NOT NULL,
                UNIQUE(station,digest))""")
            if entry:
                meta,mime,raw = entry
                db.execute("""INSERT INTO gallery(station,digest,meta,mime,picture) VALUES(?,?,?,?,?)
                              ON CONFLICT(station,digest) DO NOTHING""",
                           (station,meta['id'],json.dumps(meta,allow_nan=False),mime,raw))
                # Inserção e descarte são atômicos, inclusive se o cartão encher.
                db.execute("""DELETE FROM gallery WHERE station=? AND seq NOT IN
                              (SELECT seq FROM gallery WHERE station=? ORDER BY seq DESC LIMIT 4)""",
                           (station,station))
            entries = []
            for digest,meta,mime,raw in db.execute(
                    'SELECT digest,meta,mime,picture FROM gallery WHERE station=? ORDER BY seq DESC LIMIT 4',
                    (station,)):
                info = json.loads(meta)
                if (mime not in ('image/png','image/jpeg') or len(raw)>163840
                        or digest!=info['id'] or hashlib.sha256(raw).hexdigest()!=digest):
                    raise ValueError('Imagem inválida na galeria')
                entries.append((info,mime,raw))
            return tuple(entries)


class Channel:
    def __init__(self, p, notify, slot=1, history=None):
        self.slot, self.history = slot, history
        self.gallery = None
        self.p = p
        self.notify = notify
        self.generation = 0
        self.audio = radio.AudioFeed()
        self.mod = radio.ModulationMeter()
        self.acquisition = radio.Acquisition(radio.FS, radio.BLOCK)
        self.rds = deque(maxlen=12)
        self.broadcast = None
        self.m = None
        self.at = None
        self.error = None
        self.incidents = Incidents()
        self.trace = deque(maxlen=260)
        self.carrier = radio.CarrierEstimate()
        self.active = {}
        self.reset()

    def reset(self):
        self.rds.clear()
        self.below = dict.fromkeys(LABELS, 0)
        self.good = dict.fromkeys(LABELS, 0)
        self.silent = 0
        self.onsets = {}
        self.first_diagnostic = {}
        for row in self.incidents.rows.values():
            row['pending'] = None

    def reset_timer(self, key):
        self.below[key] = self.good[key] = 0
        self.onsets.pop(key,None)
        self.first_diagnostic.pop(key,None)
        if key in self.active:
            self.incidents.rows[key]['pending'] = None
        if key=='audio':
            self.silent = 0

    def event(self, key, kind, text, update=False):
        row = self.incidents.rows[key]
        now, epoch = time.monotonic(), time.time()
        recovered = kind == 'recovery'
        seconds = elapsed(row,now) if recovered else None
        when = row['returned'] if recovered else epoch if update else row['epoch']
        at = stamp(when)
        trigger = stamp(row['trigger']) if row['timed'] else None
        trace = [[round(now-ts,2), levels.get(key)] for ts,levels in self.trace if 0<=now-ts<=60]
        if self.history:
            detail = text
            diagnostic = self.carrier.snapshot(now,self.m.get('floor') if self.m else None)
            if kind=='alert' and not update:
                initial = self.first_diagnostic.pop(key,None)
                if initial:
                    diagnostic['onset'] = initial
                    if 'ppm' in initial:
                        detail += ('\nNo início · Desvio estimado '+f"{initial['ppm']:+.2f}".replace('.',',')+' ppm')
                    elif 'previous_ppm' in initial:
                        detail += ('\nÚltimo desvio válido '+f"{initial['previous_ppm']:+.2f}".replace('.',',')
                                   +' ppm · '+(f"{initial['age']} s antes do início" if initial['age'] else 'imediatamente antes da queda'))
            if diagnostic['floor'] is not None or 'previous_ppm' in diagnostic or 'ppm' in diagnostic:
                if 'ppm' in diagnostic:
                    reading = f"Desvio estimado {diagnostic['ppm']:+.2f} ppm"
                elif 'previous_ppm' in diagnostic and 'previous_ppm' not in diagnostic.get('onset',{}):
                    reading = f"Último desvio válido {diagnostic['previous_ppm']:+.2f} ppm há {diagnostic['age']} s"
                else:
                    reading = 'Desvio indisponível'
                if diagnostic['floor'] is not None:
                    reading += f" · Piso {diagnostic['floor']:.1f} dBFS/1 kHz"
                detail += '\nNa confirmação · '+reading.replace('.',',')
            if trigger and not update:
                detail += '\nAlerta em ' + trigger
            evidence = dict(captured=epoch,diagnostic=diagnostic,incident=row['event_id'][:10].upper(),
                            onset=row['epoch'],trigger=row['trigger'],limit=self.p['limits'].get(key),
                            marker=round(max(0,epoch-when),2),trace=trace)
            if self.audio.recorder:
                evidence['clip_id'] = str(self.slot)+'-'+row['event_id']
            self.history.append(self.slot, self.p, event=(key,kind,detail,seconds,evidence), timestamp=when)
        title = station_title(self.p)
        state = '✅ NORMALIZADO' if recovered else '🔴 ALERTA'
        lines = [f'{state}  ·  FM Sentinela', f'📻 {title}', '',
                 row['label'] if recovered else text.split(' · ',1)[-1].split('\n')[0]]
        limit = self.p['limits'].get(key)
        value = self.m[key] if key!='sdr' else None
        if value is not None:
            lines.append(f'📊 {number(value)} {unit(key)}   ·   Limite {limit} {unit(key)}')
        elif recovered:
            lines.append('Receptor · leituras retomadas')
        lines.append('🕒 Início  '+row['at'])
        if trigger:
            lines.append('🔔 Alerta  '+trigger)
        if recovered:
            lines.extend(['🏁 Retorno  '+at, '⏱ Duração  '+duration(seconds)])
        elif update:
            lines.append('Atualização  '+at)
        # A fila principal continua independente da gravação e do envio de áudio.
        graphic = dict(type='event', slot=self.slot, event_id=row['event_id'],
                       title=title, key=key, at=stamp(epoch), recovered=recovered,
                       label=row['label'], value=value, limit=limit, trace=trace,
                       duration=duration(seconds) if recovered else None)
        if trigger:
            graphic.update(onset=row['at'], trigger=trigger, returned=at if recovered else None,
                           start_age=max(0,now-row['start']),
                           end_age=max(0,now-row['end']) if recovered else 0)
        self.notify(Notice('\n'.join(lines),graphic))
        ring = self.audio.recorder
        if ring:
            category = alert_category(graphic)
            if not recovered and category in ring.rule['types'] and not row.get('recorded'):
                row['recorded'] = category
                row['clip_label'] = row['label']
                if key=='sdr':
                    age = 0
                elif update:
                    age = round(self.silent/radio.STEP)
                else:
                    age = round(self.below[key]/radio.STEP)
            elif recovered and row.get('recorded') in ring.rule['types']:
                age = 1 if key=='sdr' else round(self.good[key]/radio.STEP)
            else:
                return
            meta = dict(ident=row['event_id'], slot=self.slot, key=key, label=row['clip_label'],
                        station=ring.rule['station'], title=title, at=at, telegram=ring.rule['telegram'],
                        phase='end' if recovered else 'start')
            ring.mark(meta,age,lost=key=='sdr' and not recovered)

    def end_monitoring(self, reason, epoch, tick):
        """Uma troca administrativa não atesta que o sinal voltou."""
        if self.history and self.p['enabled']:
            self.history.append(self.slot,self.p,values=(),timestamp=epoch)
        for key,row in self.incidents.rows.items():
            if row['end'] is not None:
                continue
            row['pending'] = None
            seconds = elapsed(row,tick)
            if self.history:
                self.history.append(self.slot,self.p,timestamp=epoch,
                    event=(key,'ended',reason+' · '+row['label'],seconds))
            lines = ['⏹ ENCERRADO  ·  FM Sentinela','📻 '+station_title(self.p),'',
                     row['label'],reason,'🕒 Início  '+row['at'],
                     'Fim  '+stamp(epoch),'⏱ Duração  '+duration(seconds)]
            info = dict(type='ended',slot=self.slot,key=key,label=row['label'],
                        event_id=row['event_id'],recovered=True,duration=duration(seconds))
            self.notify(Notice('\n'.join(lines),info))

    def fault(self, text):
        self.audio.stop()
        self.broadcast = None
        if self.history:
            self.history.append(self.slot,self.p)  # Tentativa de aquisição sem amostras.
        self.trace.append((time.monotonic(),{'sdr':0}))
        self.reset()
        self.carrier.suspend('unavailable')
        self.mod.clear('Saturação' if text==SATURATION else 'Sem leitura')
        self.m = None
        self.at = stamp()
        if self.error != text:
            self.incidents.begin('sdr', text)
            self.event('sdr', 'fault', 'Receptor · ' + text, update=self.error is not None)
        if self.audio.recorder:
            self.audio.recorder.gap()
        self.error = text

    def update(self, m):
        if m['clip'] >= .1:
            if self.history:
                self.history.append(self.slot, self.p, values=[m['clip'] if k=='clip' else None
                                                              for k in appliance.METRICS])
            self.fault(SATURATION)
            return
        levels = {'sdr':1, 'rf':m['rf']}
        if 'rds_power' in m:
            m = m.copy()
            power = m.pop('rds_power')
            m['rds_raw'] = m['rds']
            if m['rf'] < self.p['limits']['rf'] or 'rf' in self.active:
                self.rds.clear()
            else:
                self.rds.append(power)
                count = int(self.p['window']/radio.STEP)
                values = list(self.rds)[-count:]
                m['rds'] = radio.db(sum(values)/len(values))
        if m['rf'] >= self.p['limits']['rf'] and 'rf' not in self.active:
            levels.update({k:m[k] for k in ('audio','pilot','rds')})
        # Cada leitura descreve o bloco que acabou de chegar. Guardar a borda
        # inicial do primeiro bloco de cada sequência, inclusive na recuperação.
        tick, epoch = time.monotonic(), time.time()
        block = (tick-radio.STEP, epoch-radio.STEP)
        self.trace.append((block[0],levels))
        suspend = m['rf'] < self.p['limits']['rf'] or 'rf' in self.active
        diag = self.carrier.observe(m,self.p,tick,suspend)
        self.mod.observe(m,tick,suspend)
        self.broadcast = None if suspend else m.get('_broadcast')
        if self.gallery and self.broadcast:
            for receipt in self.broadcast.get('_completed',()):
                self.gallery.receive(self.gallery_key,receipt)
        if 'mpx' in m or '_broadcast' in m:
            m = {k:v for k,v in m.items() if k not in ('mpx','fast','_broadcast')}
        if self.error:
            self.incidents.finish('sdr')
            self.event('sdr', 'recovery', 'Receptor · leituras retomadas')
        self.error = None
        self.m = m
        self.at = stamp()
        if self.history:
            self.history.append(self.slot, self.p, values=[
                None if suspend and k not in ('rf','clip') else m.get(k)
                for k in appliance.METRICS]+[diag.get('ppm'),m.get('floor')])
        for k in ('rf', 'audio', 'pilot', 'rds'):
            if k != 'rf' and (m['rf'] < self.p['limits']['rf'] or 'rf' in self.active):
                self.reset_timer(k)
                continue
            limit, seconds = self.p['limits'][k], self.p['delays'][k]
            value = m[k]
            low = value < limit
            good = value >= limit+1
            if k in self.active:
                row = self.incidents.rows[k]
                if not good:
                    row['pending'] = None
                elif not self.good[k]:
                    row['pending'] = block
            elif low and not self.below[k]:
                self.onsets[k] = block
                self.first_diagnostic[k] = self.carrier.snapshot(tick,m.get('floor'))
            self.below[k] = self.below[k]+radio.STEP if low else 0
            self.good[k] = self.good[k]+radio.STEP if good else 0
            if k == 'audio':
                self.silent = self.silent+radio.STEP if low and value <= -50 else 0
            reading = f'{value:.1f} {unit(k)} · limite {limit} {unit(k)}'
            if k not in self.active and self.below[k] >= seconds:
                label = SILENCE if k == 'audio' and self.silent >= seconds else LABELS[k]
                self.active[k] = label
                self.incidents.begin(k, label, self.onsets.pop(k), epoch)
                self.event(k, 'alert', f'ALERTA · {label} por {seconds} s\n{reading}')
            elif k in self.active and self.good[k] >= 2:
                self.incidents.finish(k)
                self.event(k, 'recovery', f'NORMALIZADO · {self.active.pop(k)}\n{reading}')
            elif k == 'audio' and self.active.get(k) == LABELS[k] and self.silent >= seconds:
                self.active[k] = SILENCE
                self.incidents.begin(k, self.active[k])
                self.event(k, 'alert', f'ALERTA · {SILENCE} por {seconds} s\n{reading}', update=True)

    def state(self):
        return dict(m=self.m, at=self.at, error=self.error, active=self.active, below=self.below,
                    carrier=self.carrier.current, acquisition=self.acquisition.snapshot(),
                    modulation=dict(self.mod.current, **self.mod.settings))


def station_keys(rows):
    return [[i,p['name'],p['mhz']] for i,p in enumerate(rows,1)]


def validate_scope(scope, rows=None, empty=False):
    if not isinstance(scope,list) or not (0 if empty else 1)<=len(scope)<=4:
        raise ValueError('Selecione ao menos uma emissora.')
    seen = set()
    for ref in scope:
        if (not isinstance(ref,list) or len(ref)!=3 or type(ref[0]) is not int
                or ref[0] not in (1,2,3,4) or ref[0] in seen or not isinstance(ref[1],str)
                or type(ref[2]) not in (float,int) or not 76<=ref[2]<=108
                or (rows is not None and ref not in station_keys(rows))):
            raise ValueError('Confira as emissoras e recarregue a página.')
        seen.add(ref[0])
    return scope


class Viewers:
    """Contas de consulta locais. A conta fm continua fora deste cadastro."""
    def __init__(self, path):
        self.path = path
        self.lock = threading.Lock()
        self.work = threading.BoundedSemaphore(2)
        self.users = {}
        self.available = True
        try:
            data = json.loads(path.read_text(encoding='utf8'))
            if not isinstance(data, dict):
                raise ValueError()
            for name, row in data.items():
                if (not self.valid_name(name) or not isinstance(row, dict)
                        or not re.fullmatch('[a-f0-9]{32}', row.get('salt', ''))
                        or not re.fullmatch('[a-f0-9]{64}', row.get('hash', ''))):
                    raise ValueError()
                if 'scope' in row:
                    validate_scope(row['scope'])
            self.users = data
        except FileNotFoundError:
            pass
        except (OSError, ValueError, TypeError, RecursionError):
            self.available = False
            print('Cadastro de consulta indisponível. Verifique o arquivo de usuários.', flush=True)

    @staticmethod
    def valid_name(name):
        return (isinstance(name, str) and name.casefold() != 'fm'
                and bool(re.fullmatch(r'[\w.-]{1,48}', name)))

    @staticmethod
    def derive(secret, salt):
        return hashlib.pbkdf2_hmac('sha256', secret, bytes.fromhex(salt), 600_000).hex()

    def names(self):
        with self.lock:
            return sorted(self.users, key=str.casefold) if self.available else None

    def permissions(self):
        with self.lock:
            return {name:r.get('scope') for name,r in self.users.items()}

    def change(self, data, rows=None):
        if not self.available:
            raise ValueError('Cadastro de usuários indisponível.')
        if not isinstance(data, dict) or not self.valid_name(data.get('name')):
            raise ValueError('Use letras, números, ponto, hífen ou sublinhado. O nome fm é reservado.')
        op, name = data.get('action'), data['name']
        scope = None
        if op in ('create','access') and 'scope' in data:
            data = dict(data)
            scope = validate_scope(data.pop('scope'),rows)
        if op == 'access' and scope and set(data)=={'action','name'}:
            row = {}
        elif op == 'remove' and set(data) == {'action', 'name'}:
            row = None
        elif op in ('create', 'reset') and set(data) == {'action', 'name', 'password'}:
            secret = data['password']
            if not isinstance(secret, str) or not secret or any(ch in secret for ch in '\r\n\0'):
                raise ValueError('Informe a senha.')
            salt = secrets.token_hex(16)
            with self.work:
                row = dict(salt=salt, hash=self.derive(secret.encode(), salt))
        else:
            raise ValueError('Dados de usuário inválidos.')
        with self.lock:
            if op == 'create':
                if any(s.casefold() == name.casefold() for s in self.users):
                    raise ValueError('Este usuário já existe. Use Trocar senha.')
            elif name not in self.users:
                raise ValueError('Usuário não encontrado. Recarregue a página.')
            if op=='access':
                row = dict(self.users[name])
            if scope is not None:
                row['scope'] = scope
            elif op=='reset' and 'scope' in self.users[name]:
                row['scope'] = self.users[name]['scope']
            updated = self.users.copy()
            if row is None:
                del updated[name]
            else:
                updated[name] = row
            write_json(self.path, updated)
            self.users = updated
            return sorted(updated, key=str.casefold)

    def current(self, session):
        name, row = session
        with self.lock:
            return self.users.get(name) is row

    def authenticate(self, name, secret):
        with self.lock:
            row = self.users.get(name)
        if row is None:
            return None
        with self.work:
            good = hmac.compare_digest(self.derive(secret, row['salt']), row['hash'])
        if good and self.current((name, row)):
            return name, row
        return None


IDLE_SECONDS = 15 * 60
WEB_PAGES = ('/', '/modulacao', '/analiticos', '/logs', '/configuracoes', '/atualizacoes')


class Sessions:
    """Só a interação humana renova o prazo. As leituras e o áudio não o alteram."""
    def __init__(self, password, viewers, audit=None):
        self.password = password.encode()
        self.viewers = viewers
        self.audit = audit
        self.lock = threading.Lock()
        self.active = {}
        self.failures = {}
        self.rejections = {}

    def rejected(self, address, action):
        # Uma ocorrência por IP e operação a cada 30 s para requisições sem sessão.
        if not self.audit:
            return
        now = time.monotonic()
        with self.lock:
            self.rejections = {k:t for k,t in self.rejections.items() if t > now}
            key = (address, action)
            if key in self.rejections:
                return
            self.rejections[key] = now+30
        self.audit.record('(sem sessão)', address, 'Acesso', 'Negado', action+' · Requisição inválida ou sem sessão')

    def _close(self, token, action, reason, now, ip=None):
        s = self.active.pop(token, None)
        if not s or not self.audit:
            return
        end = min(now, s['until'])
        duration = max(0, int(end-s['start']))
        detail = f'{reason} · Duração {duration//3600:02}:{duration//60%60:02}:{duration%60:02}'
        self.audit.record(s['actor'], ip or s['ip'], action, 'Sucesso', detail,
                          s['ref'], ts=time.time()-(now-end))

    def _valid(self, token, now):
        s = self.active.get(token)
        if not s:
            return None
        if s['until'] <= now:
            self._close(token, 'Expiração', '15 minutos de inatividade', now)
        elif s['viewer'] and not self.viewers.current(s['viewer']):
            self._close(token, 'Encerramento', 'Conta ou permissões alteradas', now)
        else:
            return s

    def sweep(self):
        with self.lock:
            now = time.monotonic()
            for token in list(self.active):
                self._valid(token, now)

    def watch(self):
        while True:
            time.sleep(5)
            self.sweep()
            if self.audit:
                self.audit.maintain()

    def login(self, name, secret, address, old):
        now = time.monotonic()
        actor = name if name == 'fm' or Viewers.valid_name(name) else '(inválida)'
        with self.lock:
            self.failures = {k:v for k,v in self.failures.items() if v[1] > now}
            attempts, end = self.failures.get(address, (0, now+30))
            self.failures[address] = (attempts+1, end)
            if attempts >= 6:
                if attempts == 6 and self.audit:
                    self.audit.record(actor, address, 'Login', 'Negado', 'Limite de tentativas por IP')
                return 429, None
        admin = name == 'fm' and hmac.compare_digest(secret, self.password)
        viewer = None
        if not admin and self.viewers and Viewers.valid_name(name):
            viewer = self.viewers.authenticate(name, secret)
        self.sweep()
        with self.lock:
            if not admin and (not viewer or not self.viewers.current(viewer)):
                if self.audit:
                    self.audit.record(actor, address, 'Login', 'Falha', 'Credenciais inválidas')
                return 401, None
            self.failures.pop(address, None)
            now = time.monotonic()
            self._close(old, 'Encerramento', 'Novo login no navegador', now, address)
            if len(self.active) >= 128:
                oldest = min(self.active, key=lambda k:self.active[k]['until'])
                self._close(oldest, 'Encerramento', 'Limite de sessões simultâneas', now)
            token = secrets.token_urlsafe(32)
            ref = secrets.token_hex(8)
            self.active[token] = dict(viewer=viewer, page=secrets.token_urlsafe(18),
                                      actor=name, ip=address, ref=ref, start=now, until=now+IDLE_SECONDS)
            if self.audit:
                self.audit.record(name, address, 'Login', 'Sucesso',
                                  'Administrador' if admin else 'Consulta', ref)
            return 200, token

    def get(self, token, renew=False):
        with self.lock:
            now = time.monotonic()
            s = self._valid(token, now)
            if s and renew:
                s['until'] = now+IDLE_SECONDS
            return s

    def logout(self, token, address=None):
        with self.lock:
            now = time.monotonic()
            if self._valid(token, now):
                self._close(token, 'Logout', 'Saída pelo painel', now, address)


CLIP_LABELS = {'start':'Início', 'end':'Retorno', 'both':'Início e retorno'}
CLIP_NAME = re.compile(r'([1-4])-([0-9a-f]{32})-(start|end|both)(-partial)?\.(mp3|wav)')


def clip_rule(p):
    return dict(station=[p['name'],p['mhz']], enabled=False, telegram=False,
                types=['audio','silence','rf'], before=15, after=15, days=30, mb=256)


def check_clips(rows, data):
    if not isinstance(data,list) or len(data)!=len(rows):
        raise ValueError('Confira os canais de gravação.')
    for p,r in zip(rows,data):
        if (not isinstance(r,dict) or r.keys()!=clip_rule(p).keys()
                or r['station']!=[p['name'],p['mhz']]):
            raise ValueError('A emissora mudou. Recarregue as configurações.')
        if (type(r['enabled']) is not bool or type(r['telegram']) is not bool
                or not isinstance(r['types'],list) or (r['enabled'] and not r['types'])
                or any(type(k)!=str or k not in ALERT_TYPES for k in r['types'])
                or len(r['types'])!=len(set(r['types']))
                or any(type(r[k])!=int or not 1<=r[k]<=60 for k in ('before','after'))
                or type(r['days'])!=int or r['days'] not in (7,15,30,60)
                or type(r['mb'])!=int or not 32<=r['mb']<=4096):
            raise ValueError('Selecione os tipos, 1 a 60 s por trecho e 32 a 4096 MB por canal.')
    return data


class ClipStore:
    """Publicação atômica e descarte por canal. Nenhuma escrita no caminho do SDR."""
    def __init__(self, monitor, path):
        self.monitor = monitor
        self.path = path.with_suffix('.recordings.json')
        self.folder = path.with_suffix('.clips')
        self.jobs = queue.Queue(16)
        self.uploads = queue.Queue(32)
        self.lock = threading.Lock()
        self.index = {}
        self.rules = [clip_rule(p) for p in monitor.rows]
        self.warning = ''
        if self.path.exists():
            try:
                saved = json.loads(self.path.read_text())
                for i,p in enumerate(monitor.rows):
                    if saved[i]['station']==self.rules[i]['station']:
                        self.rules[i] = check_clips([p],[saved[i]])[0]
            except (KeyError,TypeError,ValueError,IndexError,OSError):
                self.warning = 'Confira as configurações de gravação.'
        for i,c in enumerate(monitor.channels):
            self.attach(i,c)

    def attach(self,i,c):
        r = self.rules[i]
        if r['station']!=[c.p['name'],c.p['mhz']]:
            r = self.rules[i] = dict(clip_rule(c.p),days=r['days'],mb=r['mb'])
        ring = None
        if r['enabled'] and c.p['enabled']:
            ring = radio.ClipRing(r,max(c.p['delays'].values()),self.submit)
        c.audio.record(ring)

    def configure(self,data):
        check_clips(self.monitor.rows,data)
        write_json(self.path,data)
        old,self.rules = self.rules,data
        for i,c in enumerate(self.monitor.channels):
            if old[i]!=data[i]:
                self.attach(i,c)
        with contextlib.suppress(queue.Full):
            self.jobs.put_nowait(None)

    def submit(self,meta,packets):
        try:
            self.jobs.put_nowait((meta,packets))
        except queue.Full:
            self.warning = 'Fila de gravação cheia. Trecho descartado.'
            print(self.warning,flush=True)

    def scan(self):
        self.folder.mkdir(mode=0o700,exist_ok=True)
        for f in self.folder.iterdir():
            if f.is_symlink() or not f.is_file():
                continue
            match = CLIP_NAME.fullmatch(f.name)
            if match:
                st = f.stat()
                with self.lock:
                    self.index[f.name] = (int(match[1]),st.st_mtime,st.st_size)
            elif f.name.startswith('.tmp-'):
                f.unlink(missing_ok=True)

    def clean(self,slot=0,extra=0):
        now = time.time()
        with self.lock:
            items = list(self.index.items())
        sizes = {i+1:extra if i+1==slot else 0 for i in range(len(self.rules))}
        for name,(n,ts,size) in sorted(items,key=lambda item:item[1][1],reverse=True):
            if n not in sizes:
                continue
            r = self.rules[n-1]
            if ts<=now-r['days']*86400 or sizes[n]+size>r['mb']*1000000:
                (self.folder/name).unlink(missing_ok=True)
                with self.lock:
                    self.index.pop(name,None)
            else:
                sizes[n] += size

    def write(self,meta,packets):
        slot = meta['slot']
        fmt,body = radio.encode_clip(packets)
        name = f"{slot}-{meta['ident']}-{meta['phase']}"+('-partial' if meta['partial'] else '')+'.'+fmt
        if not CLIP_NAME.fullmatch(name):
            raise ValueError('Nome de gravação inválido')
        self.clean(slot,len(body))
        if shutil.disk_usage(self.folder).free < len(body)+512*1024**2:
            raise OSError('Espaço insuficiente')
        with tempfile.NamedTemporaryFile(dir=self.folder,prefix='.tmp-',delete=False) as f:
            tmp = Path(f.name)
            try:
                f.write(body)
                f.flush()
                tmp.replace(self.folder/name)
            finally:
                tmp.unlink(missing_ok=True)
        with self.lock:
            self.index[name] = (slot,time.time(),len(body))
        if meta['telegram'] and self.monitor.bot:
            self.uploads.put_nowait((name,meta))
        return name

    def lookup(self,ids):
        result = []
        with self.lock:
            for ident in ids:
                entries = []
                if ident:
                    for phase in CLIP_LABELS:
                        for suffix in ('.mp3','.wav','-partial.mp3','-partial.wav'):
                            name = ident+'-'+phase+suffix
                            if name in self.index:
                                entries.append(name)
                result.append(entries)
        return result

    def read(self,name):
        with self.lock:
            if name not in self.index or not CLIP_NAME.fullmatch(name):
                raise FileNotFoundError()
        return (self.folder/name).read_bytes()

    def upload(self,name,meta):
        r = self.rules[meta['slot']-1]
        if not (r['enabled'] and r['telegram'] and r['station']==meta['station']
                and alert_category(meta) in r['types']):
            return
        deadline = time.monotonic()+12
        for bot in self.monitor.bot.items:
            cfg = bot.config
            for key,target in destinations(cfg,'alerts').items():
                q = bot.queues.get(key)
                if not q:
                    continue
                # Somente o destino que recebeu a abertura, inclusive em mudança de gravidade.
                with sqlite3.connect(q.path) as db:
                    row = db.execute('SELECT label FROM notified WHERE event_id=?',(meta['ident'],)).fetchone()
                    pending = db.execute('SELECT 1 FROM outbox WHERE graphic LIKE ? LIMIT 1',
                                         ('%'+meta['ident']+'%',)).fetchone()
                if not row or not permitted(cfg,Notice('',dict(meta,label=row[0]))):
                    continue
                while pending and time.monotonic()<deadline and bot.config is cfg:
                    time.sleep(.25)
                    with sqlite3.connect(q.path) as db:
                        pending = db.execute('SELECT 1 FROM outbox WHERE graphic LIKE ? LIMIT 1',
                                             ('%'+meta['ident']+'%',)).fetchone()
                if pending:
                    self.warning = 'Aviso pendente no Telegram. O áudio ficou disponível nos logs.'
                    continue
                if bot.config is not cfg or self.rules[meta['slot']-1] is not r:
                    continue
                text = (f"🎧 {CLIP_LABELS[meta['phase']]} · {meta['title']}\n{row[0]} · {meta['at']} · "
                        +number(meta['seconds'])+' s'+(' · Trecho parcial' if meta['partial'] else ''))
                media = 'audio' if name.endswith('.mp3') else 'document'
                try:
                    telegram_photo(cfg['token'],self.read(name),dict(chat_id=target,caption=text),media)
                except Exception as exc:
                    print('Falha no envio de áudio',bot.number,key,type(exc).__name__,flush=True)
                    self.warning = 'Falha no envio de áudio. Consulte os logs.'

    def send_loop(self):
        while True:
            try:
                self.upload(*self.uploads.get())
            except Exception as exc:
                print('Áudio indisponível',type(exc).__name__,flush=True)

    def run(self):
        threading.Thread(target=self.send_loop,daemon=True).start()
        ready = False
        while True:
            try:
                if not ready:
                    self.scan()
                    self.clean()
                    ready = True
                try:
                    job = self.jobs.get(timeout=600)
                except queue.Empty:
                    job = None
                if job:
                    self.write(*job)
                    del job
                else:
                    self.clean()
            except Exception as exc:
                self.warning = 'Verifique a gravação e o espaço livre. '+type(exc).__name__
                print(self.warning,flush=True)
                if not ready:
                    time.sleep(30)


PANEL_TIMEOUT = 60


def remote_feed(monitor, scope):
    """Somente estado de exibição. Sem níveis, credenciais ou controles."""
    now = time.monotonic()
    result = []
    with monitor.lock:
        for c,ref in zip(monitor.channels,station_keys(monitor.rows)):
            if ref not in scope or not c.p['enabled']:
                continue
            signals = {}
            for k in LABELS:
                if c.error or not c.m:
                    state = 'unavailable'
                elif k!='rf' and ('rf' in c.active or c.below['rf']):
                    state = 'suspended'
                elif k in c.active:
                    state = 'fault'
                elif c.below[k]:
                    state = 'countdown'
                else:
                    state = 'ok'
                signals[k] = dict(state=state)
                if state=='countdown':
                    signals[k].update(seconds=c.below[k],delay=c.p['delays'][k])
            cases = c.incidents.visible(now)
            for item in cases:
                if item['key']=='sdr' and item['label']!=SATURATION:
                    item['label'] = 'Sem leitura do receptor'
            result.append(dict(slot=c.slot,name=c.p['name'],mhz=c.p['mhz'],
                               receiver='fault' if c.error else 'ok' if c.m else 'waiting',
                               signals=signals,incidents=cases))
    return result


class RemotePanels:
    """Vínculos persistentes. O código só existe durante o pareamento."""
    def __init__(self,monitor,path):
        self.monitor,self.path = monitor,path
        self.lock = threading.RLock()
        self.start = time.monotonic()
        self.pending,self.seen,self.stats = {},{},{}
        self.devices = {}
        self.available = True
        try:
            saved = json.loads(path.read_text())
            if not isinstance(saved,dict):
                raise ValueError()
            for ident,d in saved.items():
                if (not re.fullmatch('[0-9a-f]{24}',ident) or not isinstance(d,dict)
                        or not re.fullmatch('[0-9a-f]{64}',d['digest']) or not isinstance(d['name'],str)
                        or not isinstance(d['open'],dict) or type(d['last']) not in (int,float)):
                    raise ValueError()
                validate_scope(d['scope'],empty=True)
                self.check_routes(d['alerts'],d['scope'])
                for key,case in d['open'].items():
                    if (not isinstance(case,dict) or case['ref'] not in d['scope']
                            or str(case['ref'][0])!=key or type(case['start']) not in (float,int)
                            or not re.fullmatch('[0-9a-f]{32}',case['ident'])):
                        raise ValueError()
            self.devices = saved
        except FileNotFoundError:
            pass
        except (OSError,ValueError,KeyError,TypeError,RecursionError):
            self.available = False
            print('Cadastro de painéis indisponível.',flush=True)

    @staticmethod
    def check_routes(alerts,scope):
        if not isinstance(alerts,dict) or set(alerts)-{str(r[0]) for r in scope}:
            raise ValueError('Confira as emissoras dos alertas.')
        for numbers in alerts.values():
            if (not isinstance(numbers,list) or any(type(n)!=int or n not in (1,2,3,4) for n in numbers)
                    or len(numbers)!=len(set(numbers))):
                raise ValueError('Selecione os bots do painel.')

    def expire(self,now):
        self.pending = {k:v for k,v in self.pending.items() if now<v[1]}

    def public(self):
        now = time.monotonic()
        refs = station_keys(self.monitor.rows)
        with self.lock:
            self.expire(now)
            records = []
            for ident,d in self.devices.items():
                seen = self.seen.get(ident)
                age = now-(seen[0] if seen else self.start)
                state = ('online' if seen and age<PANEL_TIMEOUT else
                         'offline' if d['open'] or (d['last'] and age>=PANEL_TIMEOUT) else 'waiting')
                enabled = [r for r in d['scope'] if r in refs]
                records.append(dict(id=ident,name=d['name'],scope=enabled,
                    alerts={str(r[0]):d['alerts'].get(str(r[0]),[]) for r in enabled},
                    status=state,last=int(seen[1] if seen else d['last']),stats=self.stats.get(ident,{})))
            return dict(available=self.available,devices=records,pending=len(self.pending),timeout=PANEL_TIMEOUT)

    def change(self,req):
        if not self.available or not isinstance(req,dict):
            raise ValueError('Cadastro de painéis indisponível.')
        op = req.get('action')
        with self.lock:
            self.expire(time.monotonic())
            devices = self.devices.copy()
            ident = req.get('id')
            if op=='pair':
                code = req.get('code')
                if not isinstance(code,str) or code not in self.pending:
                    raise ValueError('Código inválido ou expirado. Confira o monitor remoto.')
                if len(devices)>=64:
                    raise ValueError('Limite de painéis atingido.')
                ident = secrets.token_hex(12)
                d = dict(digest=self.pending[code][0],last=0,open={},scope=[])
            elif op in ('edit','revoke') and isinstance(ident,str) and ident in devices:
                d = devices[ident].copy()
            else:
                raise ValueError('Painel não encontrado. Atualize a lista.')
            if op=='revoke':
                del devices[ident]
                detail = 'Acesso revogado · '+d['name']
            else:
                name = req.get('name')
                if not isinstance(name,str) or not 1<=len(name.strip())<=48 or not name.isprintable():
                    raise ValueError('Informe um nome de até 48 caracteres.')
                name = name.strip()
                if any(k!=ident and v['name'].casefold()==name.casefold() for k,v in devices.items()):
                    raise ValueError('Nome já usado por outro painel.')
                refs = validate_scope(req.get('scope'),self.monitor.rows,empty=True)
                alerts = req.get('alerts')
                self.check_routes(alerts,refs)
                opened = {k:v for k,v in d['open'].items() if v['ref'] in refs and alerts.get(k)}
                detail = ('Autorizado · ' if op=='pair' else 'Alterado · '+d['name']+' → ')+name
                for n,title,mhz in refs:
                    numbers = ', '.join(map(str,alerts.get(str(n),[]))) or 'desligado'
                    detail += f'\n0{n} · {title} {mhz} MHz · Telegram {numbers}'
                devices[ident] = dict(d,name=name,scope=refs,alerts=alerts,open=opened)
            write_json(self.path,devices)
            self.devices = devices
            if op=='pair':
                del self.pending[code]
            if op=='revoke':
                self.seen.pop(ident,None)
                self.stats.pop(ident,None)
            return detail

    @staticmethod
    def telemetry(data):
        if not isinstance(data,dict) or data.keys()-{'ip','cpu','temp','version'}:
            raise ValueError()
        if 'ip' in data:
            if not isinstance(data['ip'],str):
                raise ValueError()
            ipaddress.IPv4Address(data['ip'])
        if 'version' in data and (not isinstance(data['version'],str)
                or not re.fullmatch('[a-zA-Z0-9.+_-]{1,32}',data['version'])):
            raise ValueError()
        for k,low,high in [('cpu',0,100),('temp',-50,150)]:
            if k in data and (type(data[k]) not in (int,float) or not low<=data[k]<=high):
                raise ValueError()

    def heartbeat(self,secret,data):
        self.telemetry(data)
        if not self.available:
            raise OSError()
        digest = hashlib.sha256(secret.encode('ascii')).hexdigest()
        now,epoch = time.monotonic(),time.time()
        with self.lock:
            ident = next((k for k,d in self.devices.items() if hmac.compare_digest(digest,d['digest'])),None)
            if not ident:
                self.expire(now)
                code = next((k for k,v in self.pending.items() if v[0]==digest),None)
                if not code:
                    if len(self.pending)>=64:
                        return dict(status='busy',retry=60)
                    code = secrets.token_hex(4).upper()
                    while code in self.pending:
                        code = secrets.token_hex(4).upper()
                    self.pending[code] = (digest,now+600)
                return dict(status='pending',code=code,expires_in=int(self.pending[code][1]-now),retry=5)
            d = self.devices[ident]
            if not d['last']:
                updated = dict(d,last=epoch)
                write_json(self.path,{**self.devices,ident:updated})
                self.devices[ident] = d = updated
            self.seen[ident]=(now,epoch)
            self.stats[ident]=data
        stations = remote_feed(self.monitor,d['scope'])
        with self.lock:
            if self.devices.get(ident) is not d:
                return dict(status='retry',retry=2)
        return dict(status='ok',layout='columns',name=d['name'],retry=2,
                    timestamp=int(epoch),stations=stations)

    def allows(self,g,number):
        k = str(g['slot'])
        with self.lock:
            d = self.devices.get(g['panel'])
            return bool(d and g['ref'] in d['scope'] and number in d['alerts'].get(k,[])
                        and g['ref'] in station_keys(self.monitor.rows)
                        and self.monitor.rows[g['slot']-1]['enabled'])

    def tick(self):
        now,epoch = time.monotonic(),time.time()
        notes = []
        with self.lock:
            devices = self.devices.copy()
            rows = self.monitor.rows
            for ident,d in self.devices.items():
                if not d['last']:
                    continue
                seen = self.seen.get(ident)
                if not seen and now-self.start<PANEL_TIMEOUT:
                    continue
                last = seen[1] if seen else d['last']
                offline = now-(seen[0] if seen else self.start)>=PANEL_TIMEOUT
                opened = {}
                for ref,p in zip(station_keys(rows),rows):
                    slot = ref[0]
                    k = str(slot)
                    numbers = d['alerts'].get(k,[])
                    if not p['enabled'] or ref not in d['scope'] or not numbers:
                        continue
                    case = d['open'].get(k)
                    if case and case['ref']!=ref:
                        case = None
                    if offline:
                        opened[k] = case or dict(ref=ref,start=last,ident=secrets.token_hex(16))
                        if case:
                            continue
                        case = opened[k]
                    elif not case:
                        continue
                    title = '🔴 Painel sem comunicação' if offline else '✅ Painel reconectado'
                    text = f"{title} · FM Sentinela\n🖥 {d['name']}\n📻 {station_title(p)}"
                    text += '\nÚltimo contato antes da falha · '+stamp(case['start'])
                    if not offline:
                        text += '\nRetorno · '+stamp(last)+'\nDuração · '+duration(max(0,int(last-case['start'])))
                    else:
                        text += '\nConfira a energia e a conexão do painel.'
                    notes.append(Notice(text,dict(type='panel',slot=slot,ref=ref,panel=ident,
                        bots=numbers,label='Comunicação do painel',event_id=case['ident'],recovered=not offline)))
                if opened!=d['open'] or (seen and last-d['last']>=300):
                    devices[ident]=dict(d,open=opened,last=last)
            if notes or devices!=self.devices:
                # Registrar primeiro nas filas idempotentes. Uma repetição após queda é descartada.
                for notice in notes:
                    self.monitor.emit(notice)
                write_json(self.path,devices)
                self.devices=devices
        for notice in notes:
            if self.monitor.audit:
                self.monitor.audit.record('(sistema)','','Painéis','Sucesso',str(notice))

    def watch(self):
        while True:
            time.sleep(2)
            try:
                self.tick()
            except Exception as exc:
                print('Supervisão de painéis indisponível',type(exc).__name__,flush=True)


class Monitor:
    def __init__(self, rows, emit, live=False, config=None, history=None):
        self.history = history
        self.lock = threading.RLock()
        self.log = []
        self.config = config
        self.audit = appliance.Audit(config.with_suffix(
            '.audit.sqlite' if live else '.demo-audit.sqlite')) if config else None
        self.viewers = Viewers(config.with_suffix(".viewers.json")) if config else None
        self.live = live
        self.emit = emit
        self.bot = None
        self.rows = validate(rows)
        # O arquivo de sintonia é separado do arquivo de limites e atrasos.
        self.legacy = copy.deepcopy(rows)
        self.rf_path = config.with_suffix('.receivers.json') if config else None
        if self.rf_path and self.rf_path.exists():
            self.rows = overlay(self.rows, json.loads(self.rf_path.read_text(encoding='utf8')))
        self.channels = [Channel(p, self.note, i, history) for i,p in enumerate(self.rows, 1)]

        # Arquivo separado para manter o formato dos receptores nas reversões.
        self.mod_path = config.with_suffix('.modulation.json') if config else None
        # Separado para que as três versões anteriores leiam os quatro
        # parâmetros originais mesmo após um ajuste de potência.
        self.power_path = config.with_suffix('.mpx.json') if config else None
        self.mod_configs = {}
        if self.mod_path and self.mod_path.exists():
            try:
                records = json.loads(self.mod_path.read_text())
                self.mod_configs = {
                    k:radio.mod_settings(dict(v,power_limit=radio.DEFAULT_MOD['power_limit']))
                    for k,v in records.items() if isinstance(v,dict)}
            except (OSError, ValueError, AttributeError):
                print('Ajustes de modulação inválidos. Usando padrões.', flush=True)
        if self.power_path and self.power_path.exists():
            try:
                powers = json.loads(self.power_path.read_text())
                for key,limit in powers.items():
                    if key in self.mod_configs:
                        self.mod_configs[key] = radio.mod_settings(dict(self.mod_configs[key],power_limit=limit))
            except (OSError, ValueError, AttributeError):
                print('Ajustes de potência MPX inválidos.',flush=True)
        self.gallery = RDSGallery(config,live)
        for c in self.channels:
            self.gallery.bind(c)
            self.load_mod(c)

        self.panels = RemotePanels(self,config.with_suffix('.panels.json')) if live and config else None
        self.clips = ClipStore(self,config) if live and config else None

    @staticmethod
    def mod_key(c):
        return json.dumps([c.slot,c.p['name'],float(c.p['mhz']),c.p['port']],ensure_ascii=False)

    def load_mod(self,c):
        settings = self.mod_configs.get(self.mod_key(c))
        c.mod = radio.ModulationMeter(settings)
        c.audio.us = c.mod.settings['us']
        c.audio.trim = c.mod.settings['trim']
        c.audio.rf_limit = c.p['limits']['rf']

    def set_mod(self,data):
        with self.lock:
            if not isinstance(data,dict) or set(data)!={'slot','identity','before','settings'}:
                raise ValueError('Ajustes incompletos.')
            slot = data['slot']
            if type(slot) is not int or not 1<=slot<=len(self.channels):
                raise ValueError('Canal inválido.')
            c = self.channels[slot-1]
            if data['identity']!=self.mod_key(c) or data['before']!=c.mod.settings:
                raise ValueError('O canal mudou. Reabra os ajustes.')
            settings = radio.mod_settings(data['settings'])
            records = dict(self.mod_configs)
            records[self.mod_key(c)] = settings
            if self.mod_path:
                legacy = {k:{f:v for f,v in entry.items() if f!='power_limit'}
                          for k,entry in records.items()}
                powers = {k:entry['power_limit'] for k,entry in records.items()}
                save_settings([(self.power_path,powers),(self.mod_path,legacy)])
            self.mod_configs = records
            if settings['trim']!=c.mod.settings['trim']:
                self.load_mod(c)
            else:
                c.mod.settings = settings
                c.mod.hold = deque(c.mod.hold,maxlen=settings['hold']*4)
                c.audio.us = settings['us']
            return (f"Canal {slot:02} · {c.p['name']} · Limite {settings['limit']}% · "
                    f"Limite MPX {settings['power_limit']:+.1f} dBr · Deênfase {settings['us']} µs · Pico {settings['hold']} s · "
                    f"Correção {settings['trim']:+g}%")

    def multichannel_view(self, scope=None):
        # Uma fotografia dos canais permitidos. Sem séries, USB ou dados de configuração privada.
        stations = []
        with self.lock:
            for c,key in zip(self.channels,station_keys(self.rows)):
                if not c.p['enabled'] or (scope is not None and key not in scope):
                    continue
                valid = bool(c.m) and not c.error and (not self.live or c.acquisition.snapshot()['receiving'])
                current = c.mod.current if valid or c.error else dict(quality='Aguardando leitura')
                status = ('Falha' if c.error else 'Sem leitura' if not valid else
                          'Em alerta' if c.active else 'Contagem' if any(c.below.values()) else 'Normal')
                stations.append(dict(
                    slot=c.slot,name=c.p['name'],mhz=c.p['mhz'],status=status,
                    settings=c.mod.settings,current=current,
                    power=c.mod.power if valid else None,
                    seconds=c.mod.integrated_seconds if valid else 0,
                    service={k:c.broadcast['info'][k] for k in ('ps','rt')
                             if valid and c.broadcast and k in c.broadcast['info']},
                    ppm=c.carrier.current.get('ppm') if valid else None,
                    signal=dict(audio=c.m['audio'],rf=c.m['rf']) if valid else None,
                    spectrum=c.mod.spectrum if valid else None))
        return dict(channels=stations,live=self.live,version=appliance.VERSION)

    def rds_image(self, slot, key, scope):
        with self.lock:
            for c,station in zip(self.channels,station_keys(self.rows)):
                if c.slot!=slot or (scope is not None and station not in scope):
                    continue
                for meta,mime,picture in self.gallery.get(c.gallery_key)[0]:
                    if key==meta['id']:
                        return mime,picture
                if (c.p['enabled'] and c.m and not c.error and c.broadcast
                        and (not self.live or c.acquisition.snapshot()['receiving'])):
                    return c.broadcast.get('_images',{}).get(key)

    def modulation_view(self, slot, scope=None, after=None, stereo=None, rds=False):
        with self.lock:
            stations, selected = [], None
            for c,key in zip(self.channels,station_keys(self.rows)):
                if (not c.p['enabled'] and slot!=c.slot) or (scope is not None and key not in scope):
                    continue
                stations.append(dict(slot=c.slot,name=c.p['name'],mhz=c.p['mhz'],enabled=c.p['enabled']))
                if selected is None or c.slot==slot:
                    selected = c
            data = dict(stations=stations,live=self.live,version=appliance.VERSION)
            if selected is not None:
                c = selected
                now = time.monotonic()
                data.update(slot=c.slot,identity=self.mod_key(c),gain=None if c.p['agc'] else c.p['gain'],
                            settings=c.mod.settings,current=c.mod.current,carrier=c.carrier.current,
                            signal=c.m, acquisition=c.acquisition.snapshot())
                available = (c.p['enabled'] and c.m and not c.error and
                             (not self.live or data['acquisition']['receiving']))
                service = c.broadcast if available else None
                data['service'] = service['info'] if service else {}
                if rds:
                    entries,error = self.gallery.get(c.gallery_key)
                    data.update(gallery=[meta for meta,_,_ in entries],galleryError=error,
                                broadcast={k:v for k,v in service.items() if not k.startswith('_')} if service else None,
                                spectrumLine=c.mod.cascade[-1][1] if available and c.mod.cascade else None,
                                power=c.mod.power if available else None)
                elif stereo is not None:
                    valid = (c.p['enabled'] and c.m and not c.error and c.mod.spectrum
                             and (not self.live or data['acquisition']['receiving']))
                    data.update(stereo=c.audio.request_stereo(stereo) if valid else None,
                                spectrum=c.mod.spectrum if valid else None,
                                power=c.mod.power if valid else None)
                elif after is None:
                    data.update(series=c.mod.window(now),analysis=c.mod.analysis(now),frames=list(c.mod.frames))
                else:
                    valid = (c.p['enabled'] and c.m and not c.error and c.mod.cascade
                             and (not self.live or data['acquisition']['receiving']))
                    data.update(cascade=c.mod.waterfall(after) if valid else dict(base=0,lines=[]),
                                lr=c.audio.request_levels() if valid else None,
                                power=c.mod.power if valid else None)
                if self.live and not data['acquisition']['receiving'] and not c.error:
                    data.update(current=dict(quality='Aguardando leitura'), signal=None, carrier={},analysis=None,frames=[])
            return data

    def usb_devices(self):
        if not self.live:
            return {f'123456789abc:{i}':dict(port=f'123456789abc:{i}',path=f'Simulação {i}')
                    for i in range(1,5)}
        return usb_radio.inventory()

    def apply_choices(self, new, choices, notes):
        changed = {str(i) for i,(a,b) in enumerate(zip(self.rows,new),1)
                   if (a['name'],a['mhz'])!=(b['name'],b['mhz'])}
        if not isinstance(choices,dict) or set(choices)!=changed:
            raise ValueError('Confirme as opções para cada troca de emissora. Atualize a página.')
        files, updates, reset = [], [], False
        bots = self.bot.items if self.bot else []
        for slot in sorted(changed):
            index, policy = int(slot)-1, choices[slot]
            old = self.rows[index]
            linked = [b.number for b in bots if int(slot) in b.public()['stations']]
            if (not isinstance(policy,dict) or set(policy)!={'before','reset','linked','remove'}
                    or policy['before']!=[old['name'],old['mhz']] or policy['linked']!=linked
                    or type(policy['reset']) is not bool or not isinstance(policy['remove'],list)
                    or any(type(n) is not int or n not in linked for n in policy['remove'])
                    or len(set(policy['remove']))!=len(policy['remove'])):
                raise ValueError('Confira a emissora e os bots. Recarregue a página antes de salvar.')
            if policy['reset']:
                defaults = json.loads((ROOT/'presets.json').read_text(encoding='utf8'))[index]
                new[index].update(limits=defaults['limits'],delays=defaults['delays'])
                reset = True
            how = 'restaurados' if policy['reset'] else 'mantidos'
            notes.append(f'Canal 0{slot} · Limites e tempos '+how)
            for n in linked:
                action = 'desvinculado' if n in policy['remove'] else 'mantido'
                notes.append(f'Canal 0{slot} · Bot {n} {action}')
        for bot in bots:
            remove = {int(slot) for slot,opt in choices.items() if bot.number in opt['remove']}
            if not remove:
                continue
            remaining = sorted(set(selection(bot.config))-remove)
            cfg = dict(bot.config,stations=remaining)
            if not remaining:
                cfg.update(enabled=False,daily_enabled=False)
                notes.append(f'Bot {bot.number} desativado · sem canais')
            files.append((bot.path,cfg))
            updates.append((bot,cfg))
        if reset and self.config:
            files.append((self.config,[dict(base,limits=r['limits'],delays=r['delays'])
                                       for base,r in zip(self.legacy,new)]))
        if changed and self.clips and self.clips.path.exists():
            # O vínculo antigo não deve retornar ao reiniciar, mesmo se o nome voltar.
            rules = [dict(clip_rule(p),days=r['days'],mb=r['mb']) if str(i) in changed else r
                     for i,(p,r) in enumerate(zip(new,self.clips.rules),1)]
            files.append((self.clips.path,rules))
        if self.rf_path:
            files.append((self.rf_path,[receiver(r) for r in new]))
        with contextlib.ExitStack() as stack:
            for bot,_ in updates:
                stack.enter_context(bot.lock)
            save_settings(files)
            for bot,cfg in updates:
                bot.unlink(cfg)

    def receivers(self, changes, choices=None, notes=None):
        with self.lock:
            new = overlay(self.rows, changes)
            needed = {p['port'] for p, old in zip(new, self.rows)
                      if p['port'] and (p['port'] != old['port'] or (p['enabled'] and not old['enabled']))}
            if needed and not needed.issubset(self.usb_devices()):
                raise ValueError('Conecte o receptor e atualize a lista de portas antes de vinculá-lo.')
            for p, prev in zip(new, self.rows):
                if p['gain'] not in radio.GAINS and p['gain'] != prev['gain']:
                    raise ValueError('Escolha um ganho válido do receptor.')
            if choices is not None:
                # A edição de um bot pode esperar pela rede. Não bloquear a captura.
                if self.bot and not self.bot.edits.acquire(blocking=False):
                    raise ValueError('Um bot está sendo salvo. Tente novamente em instantes.')
                try:
                    self.apply_choices(new,choices,notes if notes is not None else [])
                finally:
                    if self.bot:
                        self.bot.edits.release()
            elif self.rf_path:
                write_json(self.rf_path,[receiver(r) for r in new])
            epoch,tick = time.time(),time.monotonic()
            changed = []
            for i,(c,p) in enumerate(zip(self.channels,new)):
                retune = tune(p) != tune(c.p)
                if retune or c.p['name']!=p['name']:
                    reason = ('Monitoramento encerrado por alteração de sintonia' if p['enabled']
                              else 'Monitoramento encerrado por desativação do canal')
                    c.end_monitoring(reason,epoch,tick)
                    c.at = c.m = c.error = c.broadcast = None
                    c.active.clear()
                    c.incidents.rows.clear()
                    c.trace.clear()
                    c.carrier = radio.CarrierEstimate()
                    c.reset()
                if retune:
                    c.generation += 1
                    c.audio.stop()
                    c.audio = radio.AudioFeed()
                    c.acquisition = radio.Acquisition(radio.FS, radio.BLOCK)
                    changed.append(i+1)
                elif p['window'] != c.p['window']:
                    c.rds.clear()
                    c.reset_timer('rds')
                reset_audio = retune or c.p['name']!=p['name']
                c.p = p
                if reset_audio:
                    self.gallery.bind(c)
                    self.load_mod(c)
                if self.clips and reset_audio:
                    self.clips.attach(i,c)
            self.rows = new
            return changed

    def note(self, body):
        if not self.live:
            body = Notice('SIMULAÇÃO · ' + body, getattr(body,'graphic',None))
        self.log = [str(body)] + self.log[:49]
        try:
            self.emit(body)
        except (OSError, sqlite3.Error) as exc:
            print('Falha ao armazenar aviso', type(exc).__name__, body, flush=True)

    def state(self, display=False, web=False, scope=None):
        with self.lock:
            channels = [c.state() for c in self.channels]
            if display or web:
                now = time.monotonic()
                for view, channel in zip(channels, self.channels):
                    view['incidents'] = channel.incidents.visible(now)
                    if web and not display:
                        # Somente os textos decodificados. A galeria e os grupos ficam na aba RDS.
                        service = channel.broadcast
                        if (channel.p['enabled'] and channel.m and not channel.error and service
                                and service.get('sync') and (not self.live or view['acquisition']['receiving'])):
                            view['rds_text'] = {k:service['info'][k] for k in ('ps','rt') if k in service['info']}
                    for item in view['incidents']:
                        if item['state']=='active' and isinstance(self.bot,Bots):
                            ident = channel.incidents.rows[item['key']]['event_id']
                            marks = self.bot.marks(ident)
                            if marks:
                                item['marks'] = marks
            rows = self.rows
            if scope is not None:
                indices = [i for i,ref in enumerate(station_keys(rows)) if ref in scope]
                rows = [dict(rows[i],slot=i+1) for i in indices]
                channels = [channels[i] for i in indices]
            return copy.deepcopy(dict(live=self.live, rows=rows,
                                      log=[] if display or web or scope is not None else self.log, channels=channels))

    def save(self, changes):
        with self.lock:
            if not isinstance(changes, list) or len(changes) != len(self.rows):
                raise ValueError('Confira a quantidade de canais')
            candidate = copy.deepcopy(self.rows)
            for p, change in zip(candidate, changes):
                if not isinstance(change, dict) or set(change) != {'limits','delays'}:
                    raise ValueError('Dados inválidos')
                p.update(change)
            validate(candidate)
            if self.config:
                legacy = [dict(base,limits=r['limits'],delays=r['delays'])
                          for base,r in zip(self.legacy,candidate)]
                write_json(self.config, legacy)
            for c, new in zip(self.channels, candidate):
                for k in LABELS:
                    if any(c.p[key][k] != new[key][k] for key in ('limits','delays')):
                        c.reset_timer(k)
                c.p = new
                c.audio.rf_limit = new['limits']['rf']
                if c.audio.recorder:
                    c.audio.recorder.resize(max(new['delays'].values()))
            self.rows = candidate

    def command(self, text, stations=None):
        command, *args = text.split() or ['/start']
        if command in ('/falhas','/falhas24h','/24h'):
            page = int(args[0]) if args and re.fullmatch(r'[1-9][0-9]{0,5}',args[0]) else 1
            return self.daily(page) if stations is None else self.daily(page, stations)
        if command not in ('/status','/ultimo'):
            return ('📡 FM Sentinela  ·  Consultas\n\n'
                    '📊 /status   Leituras dos canais ativos\n'
                    '🕘 /ultimo   Últimas medições\n'
                    '📋 /falhas   Ocorrências e duração nas últimas 24 h')
        with self.lock:
            lines = ['📡 FM Sentinela  ·  '+('Monitor ao vivo' if self.live else 'SIMULAÇÃO')]
            panels = []
            for c in self.channels:
                if not c.p['enabled'] or (stations is not None and c.slot not in stations):
                    continue
                title = station_title(c.p)
                alarm = c.error or c.active
                icon = '🔴' if alarm else '🟢' if c.m else '⚪'
                lines.append(f"\n{icon} {title}  ·  {c.at or 'iniciando'}")
                levels = []
                panels.append(dict(title=title, levels=levels, error=c.error, alarm=bool(alarm)))
                if c.m is None:
                    lines.append(c.error or 'Aguardando aquisição')
                    continue
                for k in LABELS:
                    label = NAMES[k]
                    if k != 'rf' and (c.below['rf'] or 'rf' in c.active):
                        lines.append(label+' · leitura suspensa')
                        continue
                    state = c.active.get(k, '')
                    if not state and c.below[k]:
                        state = f"{c.below[k]:g}/{c.p['delays'][k]} s"
                    levels.append([k,c.m[k],c.p['limits'][k],bool(state)])
                    lines.append(f'{label}  {number(c.m[k])} {unit(k)} {state}'.rstrip())
            if not panels:
                return 'Nenhum canal ativo. Configure as portas USB no painel.'
            return Notice('\n'.join(lines),dict(type='status', panels=panels, at=stamp()))

    def incident_snapshot(self, selected=None):
        """Capturar com self.lock. Liberar antes de consultar o banco."""
        now, tick = int(time.time()), time.monotonic()
        stations, ongoing = [], []
        for c in self.channels:
            if not c.p['enabled'] or (selected is not None and c.slot not in selected):
                continue
            identity = (c.slot, c.p['name'], c.p['mhz'])
            stations.append(identity)
            for key, row in c.incidents.rows.items():
                if row['end'] is None:
                    stop = int(row['pending'][1]) if row['pending'] else now
                    ongoing.append((*identity, key, stop, elapsed(row,tick)))
        return now,stations,ongoing

    def daily(self, page, selected=None):
        if not self.history:
            return '📋 FM Sentinela  ·  Histórico indisponível'
        with self.lock:
            now,stations,ongoing = self.incident_snapshot(selected)
            barrier = appliance.HistoryCut()
            try:
                self.history.queue.put_nowait(barrier)
            except queue.Full:
                return '⚠️ Histórico ocupado. Tente /falhas novamente em instantes.'
        if not barrier.wait(3) or barrier.last_id is None:
            return '⚠️ Não foi possível confirmar a gravação. Tente /falhas novamente.'
        try:
            coverage, incomplete = {}, set()
            closed, partial = self.history.day(now,barrier.last_id,ongoing,selected,coverage,incomplete)
        except sqlite3.Error:
            return '⚠️ Histórico indisponível. Confira o armazenamento do sistema.'
        # Entre tentativas USB, a falha do receptor continua cronometrada.
        for slot,name,mhz,key,end,_ in ongoing:
            intervals = coverage.get((slot,name,mhz))
            if key=='sdr' and intervals and 0 < end-intervals[-1][1] <= 5:
                intervals[-1] = (intervals[-1][0],end)
        return daily_notice(now, stations, closed, ongoing, page,
                            self.history.dropped or (partial and not incomplete), coverage, incomplete)


def union_seconds(ranges):
    total, cursor = 0, float('-inf')
    for start,end in sorted(ranges):
        total += max(0,end-max(start,cursor))
        cursor = max(cursor,end)
    return total


def occurrence_count(count):
    return '1 ocorrência' if count==1 else f'{count} ocorrências'


def daily_notice(now, stations, closed, ongoing, page=1, dropped=0, coverage=None, incomplete=None):
    start = now-86400
    coverage = coverage or {}
    incomplete = set(incomplete or ())
    grouped = {s:[] for s in stations}
    for identity in [*sorted(coverage),*sorted(incomplete)]:
        grouped.setdefault(identity,[])
    items = []
    for active, source in ((False,closed),(True,ongoing)):
        for slot,name,mhz,key,end,seconds,*reason in source:
            identity = slot,name,mhz
            events = grouped.setdefault(identity,[])
            if seconds is None or seconds < 0:
                incomplete.add(identity)
                continue
            begin = max(start,end-seconds)
            events.append((begin,end,key))
            state = 'active' if active else 'ended' if reason else 'normal'
            items.append((end,begin,identity,key,state))
    items.sort(reverse=True)
    def date(ts):
        return dt.datetime.fromtimestamp(ts,BRASILIA).strftime('%d/%m %H:%M')
    period = date(start)+' → '+date(now)
    total = union_seconds((b,e) for e,b,*_ in items)
    lines = ['📋 FM Sentinela  ·  Últimas 24 h',period,
             f'⏱ Tempo em falha  {duration(total)}',
             f'{occurrence_count(len(items))}  ·  {len(ongoing)} em andamento']
    if incomplete or dropped:
        lines.append('⚠️ Histórico parcial. Há registros incompletos.')
    # Evita estourar o limite de legenda ou de mensagem após muitas trocas.
    pages = max(1,(len(items)+4)//5,(len(grouped)+7)//8)
    page = min(page,pages)
    panels = []
    identities = list(grouped)
    offset = min(page-1,max(0,(len(identities)-1)//8))*8
    for identity in identities[offset:offset+8]:
        events = grouped[identity]
        slot,name,mhz = identity
        previous = identity not in stations
        title = f'{slot:02} · '+station_title(dict(name=name,mhz=mhz))
        intervals = coverage.get(identity,[])
        failures = [(b,e) for b,e,_ in events]
        seconds = union_seconds(failures)
        monitored = union_seconds(intervals)
        # Não publicar uma disponibilidade enganosa com registros anteriores
        # à medição de cobertura ou buracos dentro de uma falha.
        available = '—'
        if (monitored and identity not in incomplete and not dropped
                and union_seconds(intervals+failures)==monitored):
            available = f'{100*(monitored-seconds)/monitored:.2f}%'.replace('.',',')
        observed = duration(monitored) if monitored else '—'
        suffix = ' · anterior' if previous else ''
        lines.append(f'\n📻 {title}{suffix}\nMonitorado {observed} · Disp. {available}\n'
                     f'{occurrence_count(len(events))} · Falha {duration(seconds)}')
        stats = []
        for key in HDMI_PRIORITY:
            spans = [(b,e) for b,e,k in events if k==key]
            stats.append([key,len(spans),union_seconds(spans)])
        panels.append(dict(title=title,stats=stats,total=duration(seconds),
                           monitored=observed,availability=available,previous=previous))
    if items or pages>1:
        lines.append(f'\nOcorrências  ·  {page}/{pages}')
        for end,begin,(slot,name,_),k,state in items[(page-1)*5:page*5]:
            icon = {'active':'🔴','ended':'⏹','normal':'✅'}[state]
            label = name if len(name)<=20 else name[:19]+'…'
            when = dt.datetime.fromtimestamp(begin,BRASILIA).strftime('%d/%m %H:%M:%S')
            reason = ' · fim do monitoramento' if state=='ended' else ''
            lines.append(f'{icon} {when}  {label} · {NAMES[k]}  {duration(end-begin)}{reason}')
        if page<pages:
            lines.append(f'Próxima página → /falhas {page+1}')
    else:
        lines.append('\nNenhuma falha com duração conhecida.' if incomplete or dropped else '\n✅ Nenhuma falha registrada.')
    lines.append('Tempos recortados em 24 h, sem somar sobreposições.')
    result = Notice('\n'.join(lines),dict(type='daily',panels=panels,at=period,total=duration(total)))
    if page==1 and len(identities)>8:
        # O agendamento envia também as demais páginas de emissoras.
        result.followups = [daily_notice(now,stations,closed,ongoing,n,dropped,coverage,incomplete)
                            for n in range(2,(len(identities)+7)//8+1)]
    return result


def worker(monitor, i):
    c = monitor.channels[i]
    demo = demo_trim = None
    while True:
        if not monitor.live and demo_trim != c.audio.trim:
            demo_trim = c.audio.trim
            path = radio.ModulationPath()
            raw = radio.synthetic()
            radio.inspect(raw,path=path,trim=demo_trim)
            demo = radio.inspect(raw,path=path,trim=demo_trim)
        with monitor.lock:
            preset, generation, audio = c.p, c.generation, c.audio
            acquisition = c.acquisition
            if demo and preset['enabled']:
                c.update(demo)
        if not preset['enabled'] or demo:
            time.sleep(radio.STEP)
            continue
        port = preset['port']
        try:
            if port not in monitor.usb_devices():
                raise OSError('Sem receptor na porta vinculada')
            source = radio.stream(preset, audio, acquisition)
            with contextlib.closing(source) as stream:
                for m in stream:
                    with monitor.lock:
                        if generation != c.generation:
                            break
                        c.update(m)
        except (OSError, subprocess.SubprocessError, ValueError, RuntimeError) as exc:
            with monitor.lock:
                if generation != c.generation:
                    continue
                acquisition.interrupted(exc)
                detail = f'Sem leitura do receptor na USB {port}'
                if c.error != detail:
                    print(f'Canal {i+1} · {detail} · {exc!r}', flush=True)
                c.fault(detail)
            time.sleep(3)


class Queue:
    """Somente o processo local usa a base. Uma conexão por transação."""
    def __init__(self, path):
        self.path = str(path)
        with sqlite3.connect(self.path) as db:
            db.execute('CREATE TABLE IF NOT EXISTS outbox(id INTEGER PRIMARY KEY AUTOINCREMENT, body TEXT)')
            columns = {r[1] for r in db.execute('PRAGMA table_info(outbox)')}
            if 'graphic' not in columns:
                db.execute('ALTER TABLE outbox ADD COLUMN graphic TEXT')
            if 'report_day' not in columns:
                db.execute('ALTER TABLE outbox ADD COLUMN report_day TEXT')
            db.execute('''CREATE TABLE IF NOT EXISTS notified(
                event_id TEXT PRIMARY KEY, label TEXT NOT NULL, closed INTEGER NOT NULL DEFAULT 0)''')
            db.execute('CREATE TABLE IF NOT EXISTS daily_report(id INTEGER PRIMARY KEY, day TEXT)')
            self.rem = Reminders(db)
            self.last_day = db.execute("SELECT coalesce(max(day),'') FROM daily_report").fetchone()[0]

    def put(self, body, report_day=None, allowed=None):
        graphic = getattr(body,'graphic',None)
        with sqlite3.connect(self.path) as db:
            # Uma base por bot e destino. Gravar o marcador e o aviso na mesma transação.
            if graphic and graphic.get('type') in ('event','ended','panel') and graphic.get('event_id'):
                ident = graphic['event_id']
                db.execute('BEGIN IMMEDIATE')
                if graphic['recovered']:
                    opened = db.execute('SELECT label FROM notified WHERE event_id=? AND closed=0',
                                        (ident,)).fetchone()
                    if not opened:
                        return False
                    # O retorno acompanha o tipo que esse destino recebeu na abertura.
                    if opened[0]!=graphic['label']:
                        lines = str(body).split('\n')
                        if len(lines)>3:
                            lines[3] = opened[0]
                        graphic = dict(graphic,label=opened[0])
                        body = Notice('\n'.join(lines),graphic)
                    db.execute('UPDATE notified SET closed=1 WHERE event_id=?',(ident,))
                    if allowed and not allowed(body):
                        return False
                else:
                    if allowed and not allowed(body):
                        return False
                    added = db.execute('INSERT OR IGNORE INTO notified(event_id,label) VALUES(?,?)',
                                       (ident,graphic['label']))
                    if not added.rowcount:
                        return False
                    db.execute('DELETE FROM notified WHERE closed=1 AND rowid <= (SELECT max(rowid)-4096 FROM notified)')
            elif allowed and not allowed(body):
                return False
            if report_day:
                # A data e a mensagem entram na mesma transação, inclusive após reinício.
                changed = db.execute('''INSERT INTO daily_report(id,day) VALUES(1,?)
                    ON CONFLICT(id) DO UPDATE SET day=excluded.day
                    WHERE daily_report.day<excluded.day''', (report_day,))
                if not changed.rowcount:
                    return False
            messages = [(str(body),graphic)]
            if report_day:
                for extra in getattr(body,'followups',()):
                    meta = dict(extra.graphic)
                    if 'stations' in graphic:
                        meta['stations'] = graphic['stations']
                    messages.append((str(extra),meta))
            db.executemany('INSERT INTO outbox(body,graphic,report_day) VALUES (?,?,?)',
                           [(text,json.dumps(meta,separators=(',',':')) if meta else None,report_day)
                            for text,meta in messages])
            db.execute('DELETE FROM outbox WHERE id <= (SELECT max(id)-500 FROM outbox)')
        if report_day:
            self.last_day = report_day
        return True

    def cancel_reports(self):
        with sqlite3.connect(self.path) as db:
            db.execute('DELETE FROM outbox WHERE report_day IS NOT NULL')

    def cancel_alerts(self):
        with sqlite3.connect(self.path) as db:
            db.execute('DELETE FROM outbox WHERE report_day IS NULL')
            db.execute('DELETE FROM notified')
            db.execute('DELETE FROM reminders')
            self.rem = Reminders(db)

    def flush(self, send, alerts=True, reports=True, allowed=None):
        with sqlite3.connect(self.path) as db:
            rows = db.execute('''SELECT id,body,graphic FROM outbox WHERE
                (report_day IS NULL AND ?) OR (report_day IS NOT NULL AND ?)
                ORDER BY id LIMIT 5''', (alerts,reports)).fetchall()
            for idx, body, graphic in rows:
                notice = Notice(body,json.loads(graphic)) if graphic else body
                if allowed is None or allowed(notice):
                    send(notice)
                elif graphic and notice.graphic.get('event_id') and not notice.graphic.get('recovered'):
                    # Um aviso descartado antes do envio não deve gerar um retorno isolado.
                    db.execute('UPDATE notified SET closed=1 WHERE event_id=?',(notice.graphic['event_id'],))
                db.execute('DELETE FROM outbox WHERE id=?', (idx,))
                db.commit()
            return len(rows) == 5


def tg_api(token, method, **data):
    req = urllib.request.Request('https://api.telegram.org/bot'+token+'/'+method,
                                 json.dumps(data).encode(), {'Content-Type':'application/json'})
    try:
        with urllib.request.urlopen(req, timeout=12) as r:
            result = json.load(r)
        if result.get('ok'):
            return result['result']
    except Exception:
        pass
    raise ValueError('Telegram indisponível. Confira a conexão, o token, o chat e as permissões.') from None


# O sistema HDMI já fornece Cairo. Carregamento tardio mantém o monitor e os
# avisos em texto operantes em instalações sem a biblioteca gráfica.
class Canvas:
    def __init__(self, height, pdf_path=None):
        from ctypes import CDLL, c_void_p as P, c_int as I, c_double as D, c_char_p as S
        lib = CDLL('libcairo.so.2')
        def bind(name,result,*args):
            fn = getattr(lib,'cairo_'+name)
            fn.argtypes, fn.restype = args,result
            setattr(self,name,fn)
        bind('image_surface_create',P,I,I,I)
        bind('create',P,P)
        bind('destroy',None,P)
        bind('surface_destroy',None,P)
        bind('surface_write_to_png',I,P,S)
        bind('set_source_rgb',None,P,D,D,D)
        bind('rectangle',None,P,D,D,D,D)
        bind('fill',None,P)
        bind('move_to',None,P,D,D)
        bind('line_to',None,P,D,D)
        bind('set_line_width',None,P,D)
        bind('stroke',None,P)
        bind('select_font_face',None,P,S,I,I)
        bind('set_font_size',None,P,D)
        bind('text_extents',None,P,S,P)
        bind('show_text',None,P,S)
        self.extents = (D*6)()
        if pdf_path is None:
            self.surface = self.image_surface_create(0,1000,height)
        else:
            bind('pdf_surface_create',P,S,D,D)
            bind('surface_finish',None,P)
            bind('surface_status',I,P)
            bind('status',I,P)
            bind('show_page',None,P)
            self.surface = self.pdf_surface_create(os.fsencode(pdf_path),595.28,841.89)
        self.ctx = self.create(self.surface)

    def close(self):
        self.destroy(self.ctx)
        self.surface_destroy(self.surface)

    def png(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/'graph.png'
            if self.surface_write_to_png(self.surface,os.fsencode(path)):
                raise OSError('Falha de desenho')
            return path.read_bytes()

    def color(self, value):
        self.set_source_rgb(self.ctx,*[int(value[i:i+2],16)/255 for i in (0,2,4)])

    def rect(self,x,y,w,h,color):
        self.color(color)
        self.rectangle(self.ctx,x,y,w,h)
        self.fill(self.ctx)

    def line(self,x,y,u,v,color,width=3):
        self.color(color)
        self.move_to(self.ctx,x,y)
        self.line_to(self.ctx,u,v)
        self.set_line_width(self.ctx,width)
        self.stroke(self.ctx)

    def text(self,x,y,text,size,color='f3f7ff',bold=True,right=False,limit=916):
        self.color(color)
        self.select_font_face(self.ctx,b'DejaVu Sans',0,int(bold))
        self.set_font_size(self.ctx,size)
        label = str(text)
        def width():
            self.text_extents(self.ctx,label.encode(),self.extents)
            return self.extents[4]
        while width()>limit and len(label)>1:
            label = label[:-2]+'…'
        self.move_to(self.ctx,x-width() if right else x,y)
        self.show_text(self.ctx,label.encode())


MINT, BLUE, RED, GOLD = '63efc0','8dcaff','ff7285','ffce76'
MUTED, EDGE, BG, CARD = 'acc1d8','2b415b','091322','122338'


# O atualizador recebe este módulo também em instalações anteriores à v0.2.0.
PDF_KINDS = dict(alert='Alerta',fault='Falha do receptor',recovery='Normalização',ended='Fim do monitoramento')
PDF_METRICS = dict(rf='Sinal de RF',audio='Áudio L+R',pilot='Piloto 19 kHz',rds='RDS 57 kHz',sdr='Receptor')
INK, SUB, TEAL, CRIMSON, HAIR = '10263d','496177','007869','bb354b','d8e3eb'


def pdf_date(ts, fmt='%d/%m/%Y %H:%M:%S'):
    return dt.datetime.fromtimestamp(ts,BRASILIA).strftime(fmt)


def pdf_series(db, sid, key, ts, detail, blob, now):
    """Prefere a captura original. O legado só possui estatística por minuto."""
    if blob:
        try:
            raw = json.loads(zlib.decompress(blob))
            capture = float(raw['captured'])
            limit = None if key=='sdr' else float(raw['limit'])
            points = [(60-age,v,v,v) for age,v in raw['trace']
                      if 0<=age<=60 and v is not None and math.isfinite(v)]
            if points and math.isfinite(capture) and (limit is None or math.isfinite(limit)):
                return dict(fine=True,points=points,limit=limit,at=capture,mark=60-raw['marker'],
                            incident=raw.get('incident'),onset=raw.get('onset'),trigger=raw.get('trigger'))
        except (ValueError,KeyError,TypeError,zlib.error,OverflowError):
            pass
    if key not in appliance.METRICS[:4]:
        return None
    minute = ts//60
    points = db.execute(f'''SELECT minute-?,{key}_lo,{key}_total/{key}_n,{key}_hi
        FROM readings WHERE station=? AND minute BETWEEN ? AND ? AND {key}_n>0 ORDER BY minute''',
        (minute-5,sid,minute-5,min(minute+5,now//60))).fetchall()
    if not points:
        return None
    match = re.search(r'limite\s+(-?\d+(?:[.,]\d+)?)\s*dB',detail,re.I)
    return dict(fine=False,points=points,limit=float(match[1].replace(',','.')) if match else None,
                at=minute*60,mark=5)


class LogPDF(Canvas):
    """A4 vetorial. Linhas lidas por cursor, sem acumular o relatório na RAM."""
    def __init__(self,path,params,now,audit,live):
        super().__init__(0,path)
        self.params,self.now,self.audit,self.live = params,now,audit,live
        self.page_no = 0
        self.active = {}
        self.title = 'Auditoria do painel' if audit else 'Monitoramento de FM'
        self.period = pdf_date(now-3600*int(params.get('hours',24)))+'   a   '+pdf_date(now)
        self.ref = secrets.token_hex(5).upper()

    def put(self,x,y,s,pt=10,ink=INK,bold=False,right=False,width=520):
        self.text(x,y,str(s).replace('\0',' '),pt,ink,bold,right,width)

    def wrap(self,s,width,pt=9):
        self.select_font_face(self.ctx,b'DejaVu Sans',0,0)
        self.set_font_size(self.ctx,pt)
        for paragraph in str(s).replace('\0',' ').splitlines():
            line = ''
            for word in paragraph.split():
                test = (line+' '+word).strip()
                self.text_extents(self.ctx,test.encode(),self.extents)
                if self.extents[4]<=width:
                    line = test
                    continue
                if line:
                    yield line
                line = ''
                for char in word:
                    self.text_extents(self.ctx,(line+char).encode(),self.extents)
                    if self.extents[4]>width:
                        yield line
                        line = ''
                    line += char
            if line:
                yield line

    def page(self,section):
        if self.page_no:
            self.show_page(self.ctx)
        self.page_no += 1
        self.rect(0,0,596,50,INK)
        for n,h in enumerate((9,18,26,14,7)):
            self.rect(32+n*5,25-h/2,3,h,'61eac4')
        self.put(66,30,'FM Sentinela',14,'ffffff',True)
        self.put(563,29,section.upper(),9,'9ef3da',True,True)
        self.put(32,71,self.period,9,SUB,True)
        self.put(563,71,'Brasília  •  UTC−03' if self.live else 'SIMULAÇÃO  •  Brasília',9,
                 SUB if self.live else CRIMSON,True,True)
        self.line(32,790,563,790,HAIR,.8)
        self.put(32,809,f'FM Sentinela   /   v{appliance.VERSION}   /   {self.ref}',8,SUB,True)
        self.put(293,809,'Emitido em '+pdf_date(self.now),8,SUB)
        self.put(563,809,f'Pág. {self.page_no:02}',8,TEAL,True,True)

    def station(self,sid):
        _,slot,name,mhz = self.stations[sid]
        return f'{slot:02}   /   {name}   ·   {number(mhz)} MHz'

    def summary(self,db,data,sql,args,order):
        self.stations = {s[0]:s for s in data.get('stations',())}
        self.page('Relatório de auditoria' if self.audit else 'Relatório de transmissão')
        self.put(32,109,self.title,23,INK,True)
        p = self.params
        sort = 'Mais recentes' if order=='DESC' else 'Mais antigos'
        if self.audit:
            heading = 'Conta   /   '+(p.get('actor') or 'Todas as contas')
            subtitle = (p.get('action') or 'Todas as ações')+'   ·   '+(p.get('result') or 'Todos os resultados')
            category,group = 'result','action'
        else:
            sid = int(p.get('station',0))
            if sid and sid not in self.stations:
                raise ValueError()
            heading = self.station(sid) if sid else 'Todas as emissoras'
            subtitle = PDF_METRICS.get(p.get('metric'),'Todos os parâmetros')+'   ·   '+PDF_KINDS.get(p.get('kind'),'Todas as classificações')
            category,group = 'kind','metric'
        self.put(33,134,heading,12,TEAL,True)
        self.put(33,153,subtitle+'   ·   '+sort,9.5,SUB)
        counts = dict(db.execute('SELECT '+category+',count(*)'+sql+' GROUP BY '+category,args))
        if self.audit:
            results = [('Sucesso','Sucessos'),('Falha','Falhas'),('Negado','Negados'),('Solicitado','Solicitações')]
        else:
            results = [('alert','Alertas'),('fault','Falhas de SDR'),('recovery','Normalizações'),('ended','Encerramentos')]
        for j,(key,label) in enumerate([(None,'Registros')]+results):
            x = 32+j*108
            self.rect(x,172,99,62,INK if not j else 'eef4f7')
            self.put(x+9,191,label,8,'aff5e0' if not j else SUB,True,width=82)
            self.put(x+9,219,data['count'] if not j else counts.get(key,0),19,
                     'ffffff' if not j else INK,True,width=82)
        total = data.get('failure_time')
        if total:
            self.rect(32,248,531,53,'e3f6ef')
            self.put(44,269,'Tempo em falha'+('  ·  parcial' if total['partial'] else ''),11,TEAL,True)
            self.put(550,270,duration(total['seconds']),16,TEAL,True,True)
            self.put(44,288,'Sobreposições contadas uma vez. A classificação só filtra a lista.'+
                     (' Inclui falha em curso.' if total['active'] else ''),8,SUB)
        else:
            first,last = db.execute('SELECT min(ts),max(ts)'+sql,args).fetchone()
            if first is None:
                self.put(33,275,'Nenhum registro corresponde aos filtros neste período.',11,TEAL,True)
            else:
                for j,(label,ts) in enumerate([('Primeiro registro',first),('Último registro',last)]):
                    self.put(33+270*j,262,label,9,SUB)
                    self.put(33+270*j,284,pdf_date(ts),12,INK,True)
        self.put(32,334,'Ações mais registradas' if self.audit else 'Registros por parâmetro',14,INK,True)
        self.put(562,334,'TEMPO EM FALHA' if total else 'QUANTIDADE',8,SUB,True,True)
        if total:
            self.put(455,334,'REGISTROS',8,SUB,True,True)
        groups = list(db.execute('SELECT '+group+',count(*)'+sql+' GROUP BY '+group+' ORDER BY 2 DESC,1 LIMIT 6',args))
        if not self.audit:
            by_key = dict(groups)
            groups = [(label,by_key.get(k,0)) for k,label in PDF_METRICS.items() if not p.get('metric') or p['metric']==k]
        maximum = max([1]+[count for _,count in groups])
        for index,(name,count) in enumerate(groups):
            y = 363+index*24
            self.put(33,y,name,9,INK,True,width=146)
            w = 203 if total else 319
            self.rect(188,y-8,w,8,'e9eff4')
            self.rect(188,y-8,w*count/maximum,8,TEAL)
            self.put(455 if total else 562,y,count,10,INK,True,True)
            if total:
                key = next(k for k,v in PDF_METRICS.items() if v==name)
                info = data['times'][key]
                self.put(562,y,duration(info['seconds'])+(' *' if info['partial'] else ''),10,TEAL,True,True)
        y = 363+len(groups)*24+28
        if self.audit:
            people = db.execute('SELECT count(distinct actor)'+sql,args).fetchone()[0]
            self.put(32,y,'Contas distintas no recorte',12,INK,True)
            self.put(562,y,people,12,TEAL,True,True)
        else:
            self.put(32,y,'Emissoras no recorte',13,INK,True)
            self.put(562,y,'REGISTROS',8,SUB,True,True)
            if not groups or not data['count']:
                self.put(32,y+24,'Sem eventos registrados.',9,SUB)
            for sid,count in db.execute('SELECT station,count(*)'+sql+' GROUP BY station ORDER BY 2 DESC,1',args):
                if y>615:
                    self.page('Emissoras  /  Registros por sintonia')
                    y = 90
                y += 22
                self.line(32,y+7,563,y+7,HAIR,.65)
                self.put(33,y,self.station(sid),9.5,INK,width=455)
                self.put(562,y,count,10,TEAL,True,True)
        notes = (['A auditoria inclui as ações, contas, endereços e referências de sessão registrados pelo painel.',
                  'Documento de acesso administrativo. Compartilhe apenas com pessoas autorizadas.'] if self.audit else [
                  'Cada linha do log é um registro. Alerta e normalização da mesma falha contam separadamente.',
                  'A duração inclui o tempo de disparo. Encerrar o monitoramento não confirma retorno do sinal.',
                  'Curvas de 60 s mostram as leituras disponíveis. No histórico por minuto, as barras indicam mínimo e',
                  'máximo e a linha mostra a média. Lacunas indicam ausência de dados. O RDS mede energia em 57 kHz.'])
        self.rect(32,655,531,121,'f0f5f8')
        self.put(44,672,'COMO LER ESTE RELATÓRIO',8.5,SUB,True)
        if not self.audit:
            notes.append('A linha vermelha marca o evento ou seu minuto. O tracejado indica o limite registrado na época.')
            if total:
                notes.append('Os tempos por parâmetro podem se sobrepor. O asterisco indica duração parcial.')
        for n,line in enumerate(notes):
            self.put(44,688+n*13,line,8.5,SUB,width=506)
        if data.get('error') or data.get('dropped'):
            self.put(44,767,'Histórico parcial. Verifique a gravação e os registros perdidos no painel.',8.5,CRIMSON,True)

    def plot(self,y,key,series):
        self.rect(33,y,529,112,'f3f7fa')
        if not series:
            self.put(48,y+48,'Sem curva disponível para este registro',11,SUB,True)
            self.put(48,y+69,'O histórico não contém medições válidas deste parâmetro na janela do evento.',9,SUB)
            return
        pts,limit,fine = series['points'],series['limit'],series['fine']
        low,high = min(p[1] for p in pts),max(p[3] for p in pts)
        if key=='sdr':
            lo,hi = 0,1
            summary = 'Disponibilidade da leitura'
        else:
            lo,hi = min(low,limit) if limit is not None else low,max(high,limit) if limit is not None else high
            pad = max(1,(hi-lo)*.12)
            lo,hi = lo-pad,hi+pad
            summary = f'Mín. {number(low)}   Máx. {number(high)}'
            if limit is not None:
                summary += f'   Limite {number(limit)}'
            summary += ' '+unit(key)
        at = series['at']
        source = ('Captura de 60 s  ·  '+pdf_date(at,'%d/%m %H:%M:%S') if fine else 'Histórico por minuto  ·  média e extremos')
        self.put(44,y+16,source,8.3,SUB,True,width=223)
        self.put(551,y+16,summary,8.3,TEAL,True,True,278)
        X = lambda v: 83+451*v/(60 if fine else 10)
        Y = lambda v: y+87-56*(v-lo)/(hi-lo)
        for value in ([hi,lo] if key=='sdr' else [hi,(hi+lo)/2,lo]):
            self.line(83,Y(value),534,Y(value),HAIR,.65)
            label = ('OK' if value else 'Falha') if key=='sdr' else number(value)
            self.put(76,Y(value)+2.5,label,7.4,SUB,right=True,width=39)
        if limit is not None:
            for x in range(83,530,7):
                self.line(x,Y(limit),x+4,Y(limit),'bb791e',.95)
        mark = series['mark']
        if 0<=mark<=(60 if fine else 10):
            self.line(X(mark),y+25,X(mark),y+91,'b34856',.85)
        prev = None
        # Traçar a curva em um só caminho vetorial, preservando lacunas.
        self.color(TEAL)
        self.set_line_width(self.ctx,1.25)
        for t,a,b,c in pts:
            if prev and 0<t-prev[0]<=(.6 if fine else 1):
                self.line_to(self.ctx,X(t),Y(b))
            else:
                self.move_to(self.ctx,X(t),Y(b))
            prev = t,b
        self.stroke(self.ctx)
        prev = None
        for t,a,b,c in pts:
            x,yy = X(t),Y(b)
            if not fine:
                self.rect(x-2.2,Y(c),4.4,max(.9,Y(a)-Y(c)),'8ccfc4')
            if not fine or not prev or t-prev[0]>.6 or key=='sdr':
                self.rect(x-1.4,yy-1.4,2.8,2.8,TEAL)
            prev = t,b
        for i in range(6):
            tick = at-60+i*12 if fine else at-300+i*120
            self.put(83+i*90.2-(17 if fine else 11),y+104,pdf_date(tick,'%H:%M:%S' if fine else '%H:%M'),7.5,SUB)

    def events(self,db,sql,args,order):
        y = 800
        for n,(ident,ts,sid,key,kind,detail,seconds,blob) in enumerate(db.execute(
                'SELECT id,ts,station,metric,kind,detail,duration,evidence'+sql+f' ORDER BY ts {order},id {order}',args),1):
            series = pdf_series(db,sid,key,ts,detail,blob,self.now)
            if series and series.get('incident'):
                detail = detail.split('\nAlerta em ')[0]
                timing = 'Ocorrência '+series['incident']+'   /   Início '+pdf_date(series['onset'])
                if series.get('trigger'):
                    timing += '   /   Disparo '+pdf_date(series['trigger'],'%d/%m %H:%M:%S')
            else:
                timing = ''
            detail = re.sub(r'^(ALERTA|NORMALIZADO|Receptor) · ','',detail)
            detail = re.sub(r'(-?\d+)\.(\d+) (dB[Fr])',r'\1,\2 \3',detail)
            # Separar a medição da confirmação evita quebrar a unidade do piso espectral.
            head, mark, confirmed = detail.partition('\nNa confirmação · ')
            lines = list(self.wrap('   ·   '.join(head.splitlines()),505,9))
            if mark:
                lines.extend(self.wrap('Na confirmação · '+confirmed,505,9))
            if timing:
                lines.extend(self.wrap(timing,505,9))
            height = 204+12*max(0,len(lines)-1)
            if y+height>780:
                self.page('Eventos de RF  /  Detalhamento')
                y = 90
            accent = TEAL if kind=='recovery' else SUB if kind=='ended' else CRIMSON
            self.rect(32,y,531,27,INK)
            self.rect(32,y,4,27,accent)
            caption = f'{n:03}    '+self.station(sid)
            self.select_font_face(self.ctx,b'DejaVu Sans',0,1)
            self.set_font_size(self.ctx,9.5)
            self.text_extents(self.ctx,caption.encode(),self.extents)
            self.put(44,y+18,caption,9.5*min(1,348/max(1,self.extents[4])),'ffffff',True,width=351)
            when = ('Retorno  ' if kind=='recovery' else 'Fim  ' if kind=='ended' else '')+pdf_date(ts)
            self.put(551,y+18,when,8.5,'d9edfa',True,True,148)
            self.put(44,y+46,PDF_KINDS[kind]+'   /   '+PDF_METRICS[key],11,accent,True)
            right = f'Registro #{ident}'
            if kind in ('recovery','ended'):
                right = 'Duração  '+(duration(seconds) if seconds is not None and seconds>=0 else 'indisponível')+'    ·    '+right
            elif series and series.get('incident') in self.active:
                right = 'Em curso  '+duration(self.active[series['incident']])+'    ·    '+right
            self.put(551,y+46,right,8.6,SUB,True,True,234)
            for j,line in enumerate(lines):
                self.put(44,y+63+j*12,line,9)
            self.plot(y+height-128,key,series)
            y += height+15

    def audit_rows(self,db,sql,args,order):
        y = 800
        for n,(ident,ts,actor,ip,action,result,detail,ref) in enumerate(db.execute(
                'SELECT id,ts,actor,ip,action,result,detail,ref'+sql+f' ORDER BY ts {order},id {order}',args),1):
            meta = f'Conta  {actor}    /    IP  {ip or "—"}    /    Sessão  {ref or "—"}    /    #{ident}'
            lines = list(self.wrap(meta,506))+list(self.wrap(detail,506))
            continued = False
            while lines:
                if y+min(50+12*len(lines),180)>778:
                    self.page('Auditoria  /  Detalhamento')
                    y = 90
                self.rect(32,y,531,25,'eaf2f6')
                self.put(42,y+17,f'{n:03}    {pdf_date(ts)}    /    {action}'+('  ·  continuação' if continued else ''),
                         9,INK,True,width=401)
                self.put(551,y+17,result,9,TEAL if result=='Sucesso' else CRIMSON,True,True,104)
                y += 41
                take = int((778-y)//12)
                for line in lines[:take]:
                    self.put(42,y,line,9,SUB)
                    y += 12
                lines = lines[take:]
                continued = True
                y += 12

    def draw(self,db,data,sql,args,order):
        self.summary(db,data,sql,args,order)
        if self.audit:
            self.audit_rows(db,sql,args,order)
        else:
            self.events(db,sql,args,order)
        self.show_page(self.ctx)
        self.surface_finish(self.surface)
        if self.status(self.ctx) or self.surface_status(self.surface):
            raise OSError('Não foi possível concluir o PDF.')
        return data['count']


def render(g):
    event = g['type']=='event'
    height = (692 if g.get('trigger') else 610) if event else 230 + 350 * max(2,len(g['panels']))
    c = Canvas(height)
    try:
        accent = RED if event and not g['recovered'] else MINT
        c.rect(0,0,1000,height,BG)
        c.rect(0,0,1000,7,accent)
        for i,h in enumerate((15,32,49,25,12)):
            c.rect(40+i*10,54-h/2,6,h,MINT)
        c.text(106,65,'FM Sentinela',32)
        c.text(960,64,g['at'],25,MUTED,False,True)
        c.rect(40,96,920,2,EDGE)
        if event:
            draw_event(c,g,accent)
        else:
            daily = g['type']=='daily'
            c.text(40,157,'Falhas em 24 horas' if daily else 'Monitor de transmissão',39)
            if daily:
                c.text(960,155,'Tempo em falha   '+g['total'],27,GOLD,True,True)
            for i,panel in enumerate(g['panels']):
                draw_panel(c,panel,190+350*i,BLUE if i else MINT,daily)
            footer = ('Barras por duração relativa ao maior tempo de cada canal.' if daily else
                      'O traço vertical marca o limite de alerta de cada parâmetro.')
            c.text(40,height-22,footer,23,MUTED,False)
        return c.png()
    finally:
        c.close()


def draw_panel(c,p,y,accent,daily):
    c.rect(40,y,920,328,CARD)
    c.rect(40,y,920,5,accent)
    c.text(65,y+53,p['title'],32,limit=624)
    badge = p['total'] if daily else ('ALERTA' if p['alarm'] else 'NORMAL' if p['levels'] else 'AGUARDANDO')
    c.text(932,y+53,badge,26,RED if not daily and p['alarm'] else accent,True,True)
    c.rect(65,y+74,868,2,EDGE)
    if daily:
        if 'monitored' in p:
            caption = ('Anterior' if p['previous'] else 'Atual')+'   ·   Monitorado '+p['monitored']
            c.text(65,y+108,caption,23,MUTED)
            c.text(933,y+108,'Disponibilidade '+p['availability'],23,accent,True,True)
        maximum = max(1,max(t for k,n,t in p['stats']))
        for j,(key,count,seconds) in enumerate(p['stats']):
            base = y+151+39*j
            c.text(65,base,NAMES[key],25)
            c.text(350,base,count,25,MUTED,True,True)
            c.rect(380,base-16,365,12,EDGE)
            c.rect(380,base-16,365*seconds/maximum,12,accent)
            c.text(933,base,duration(seconds),26,right=True)
        return
    if not p['levels']:
        c.text(65,y+183,p['error'] or 'Aguardando leitura',28,MUTED,limit=865)
        return
    for j,key in enumerate(LABELS):
        base = y+122+57*j
        c.text(65,base,NAMES[key],25)
        item = next((r for r in p['levels'] if r[0]==key),None)
        if not item:
            c.text(933,base,'Suspenso',25,MUTED,False,True)
            continue
        _,value,limit,warning = item
        lo,hi = MINIMUM[key],MAXIMUM[key]
        def scaled(v):
            return max(0,min(1,(v-lo)/(hi-lo)))
        color = RED if warning else accent
        for n in range(40):
            c.rect(300+n*10,base-18,8,17,color if n<40*scaled(value) else EDGE)
        c.rect(300+398*scaled(limit),base-25,3,31,'ffffff')
        c.text(933,base,number(value)+' '+unit(key),26,color,True,True)


def draw_event(c,g,accent):
    c.text(40,156,g['title'],36,limit=598)
    c.text(960,154,'NORMALIZADO' if g['recovered'] else 'EM ALERTA',30,accent,True,True)
    c.text(40,210,g['label'],30,MUTED,limit=615)
    if g['duration']:
        c.text(960,210,'Duração   '+g['duration'],28,right=True)
    c.rect(40,245,920,328,CARD)
    key, samples = g['key'],g['trace']
    binary = key=='sdr'
    if binary:
        lo,hi = 0,1
        c.text(65,295,'Leitura do receptor',30,accent)
        c.text(930,294,'Últimos 60 s',24,MUTED,False,True)
    else:
        units = unit(key)
        limit = g['limit']
        vals = [v for _,v in samples if v is not None]+[limit,g['value']]
        lo,hi = int(min(vals))-3,int(max(vals))+3
        c.text(65,295,NAMES[key]+'   '+number(g['value'])+' '+units,29,accent)
        c.text(934,294,'Limite   '+str(limit)+' '+units,25,GOLD,True,True)
    def ordinate(value):
        return 492-144*(value-lo)/(hi-lo)
    if g.get('trigger'):
        # Faixa limitada aos 60 s visíveis. O fim exclui a confirmação de retorno.
        left = 929-min(g['start_age'],60)*764/60
        right = 929-min(g['end_age'],60)*764/60
        c.rect(left,348,max(0,right-left),144,'392737')
        for j,(label,value) in enumerate((('Início',g['onset']),('Alerta',g['trigger']),
                                         ('Retorno',g['returned']))):
            x = 60+310*j
            c.text(x,615,label,23,MUTED)
            c.text(x,655,value or 'Em andamento',26,MINT if j==2 and value else 'ffffff')
    for i in range(3):
        if binary and i==1:
            continue
        y = 348+i*72
        label = ('OK' if not i else 'Falha') if binary else number(hi-i*(hi-lo)/2)
        c.text(143,y+7,label,21,MUTED,False,True)
        c.rect(165,y,764,2,EDGE)
    if not binary:
        for x in range(165,927,20):
            c.rect(x,ordinate(limit),12,3,GOLD)
    prev = None
    for age,value in samples:
        if value is None:
            prev = None
            continue
        x,y = 929-age*764/60,ordinate(value)
        if prev and x-prev[0] <= (42 if binary else 11):
            if binary:
                c.line(*prev,x,prev[1],accent,4)
                c.line(x,prev[1],x,y,accent,4)
            else:
                c.line(*prev,x,y,accent,4)
        else:
            c.rect(x-3,y-3,6,6,accent)
        prev = x,y
    if prev:
        c.rect(prev[0]-6,prev[1]-6,12,12,accent)
    for j,label in enumerate(('−60 s','−45 s','−30 s','−15 s','Agora')):
        c.text(165+191*j-(34 if 0<j<4 else 0),545,label,21,MUTED,False,j==4)


class PhotoRejected(Exception):
    """Falha confirmada pelo Telegram. É possível tentar enviar somente o texto."""


def telegram_photo(token, image, fields, media='photo'):
    method,filename,mime = {'photo':('sendPhoto','sentinela.png','image/png'),
                            'audio':('sendAudio','sentinela.mp3','audio/mpeg'),
                            'document':('sendDocument','sentinela.wav','audio/wav')}[media]
    boundary = secrets.token_hex(20)
    parts = []
    for key, value in fields.items():
        val = json.dumps(value) if isinstance(value,dict) else str(value)
        parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="{key}"\r\n\r\n{val}\r\n'.encode())
    parts.extend([f'--{boundary}\r\nContent-Disposition: form-data; name="{media}"; filename="{filename}"\r\nContent-Type: {mime}\r\n\r\n'.encode(),
                  image,f'\r\n--{boundary}--\r\n'.encode()])
    req = urllib.request.Request('https://api.telegram.org/bot'+token+'/'+method,
            b''.join(parts), {'Content-Type':'multipart/form-data; boundary='+boundary})
    try:
        with urllib.request.urlopen(req, timeout=12) as response:
            status = json.load(response).get('ok')
            if status is False:
                raise PhotoRejected()
            if status is not True:
                raise OSError('Envio de imagem sem confirmação.')
    except urllib.error.HTTPError as exc:
        if exc.code in (400,403,413):
            raise PhotoRejected() from None
        raise


def deliver(token, target, notice, private=False):
    # A legenda é segura inclusive com caracteres especiais nos nomes de emissoras.
    title, _, body = str(notice).partition('\n')
    caption = ('<b>'+html.escape(title)+'</b>\n'+html.escape(body)).strip()
    fields = dict(chat_id=target, parse_mode='HTML')
    if private:
        fields['reply_markup'] = dict(keyboard=[['/status','/falhas']],resize_keyboard=True)
    graphic = getattr(notice,'graphic',None)
    if graphic and graphic.get('type') in ('ended','panel'):
        graphic = None
    fits = len(notice.encode('utf-16-le')) <= 2048
    photo_caption = caption
    if graphic and graphic.get('type')=='daily' and not fits:
        # Os quadros contêm os totais de cada emissora. Preservar a lista de
        # ocorrências na legenda sem duplicar todos os quadros em texto.
        overview = body.split('\n\n📻',1)[0]
        _,sep,events = body.partition('\n\nOcorrências')
        compact = overview+sep+events
        photo_caption = '<b>'+html.escape(title)+'</b>\n'+html.escape(compact)
        fits = len((title+'\n'+compact).encode('utf-16-le')) <= 2048
    if graphic and fits:
        try:
            image = render(graphic)
        except Exception as exc:
            print('Envio em texto:',type(exc).__name__,flush=True)
        else:
            try:
                telegram_photo(token, image, dict(fields,caption=photo_caption))
                return
            except PhotoRejected:
                pass
            # Se a resposta se perdeu, a foto pode ter chegado. A fila controla a
            # nova tentativa sem disparar uma segunda mensagem de texto imediata.
    tg_api(token,'sendMessage', text=caption, **fields)


TARGETS = {'private':'Privado', 'group':'Grupo'}


def routes(cfg):
    """Configurações anteriores usavam só o grupo, quando preenchido."""
    if 'routes' in cfg:
        return cfg['routes']
    target = 'group' if cfg.get('chat') and cfg['chat'] != cfg['owner'] else 'private'
    return dict(alerts=[target], reports=[target])


def destinations(cfg, kind=None):
    if not cfg['enabled']:
        return {}
    selected = routes(cfg)
    return {k: int(cfg['owner'] if k == 'private' else cfg['chat']) for k in TARGETS
            if (kind != 'reports' and k in selected['alerts']) or
               (kind != 'alerts' and cfg.get('daily_enabled') and k in selected['reports'])}


def first_day(cfg, target):
    return cfg.get('report_from', {}).get(target, cfg.get('daily_from', ''))


CHANNELS = (1,2,3,4)


class BotSelectionError(ValueError):
    """Mensagens fixas do seletor, sem conteúdo fornecido pelo cliente."""


def selection(cfg):
    # O único bot das versões anteriores recebia todos os canais.
    return tuple(cfg.get('stations',CHANNELS))


ALERT_TYPES = dict(audio='Áudio baixo', silence='Possível silêncio', rf='RF baixa',
                   pilot='Piloto 19 kHz', rds='RDS 57 kHz', sdr='Falha no receptor',
                   clip='Saturação')


def alert_category(graphic):
    key = graphic.get('key')
    if key=='audio' and graphic.get('label')==SILENCE:
        return 'silence'
    if key=='sdr' and graphic.get('label')==SATURATION:
        return 'clip'
    return key


def alert_types(cfg):
    # A v0.1.4 não possuía filtro de tipos. Preservar todos até o primeiro ajuste.
    saved = cfg.get('alert_types',{})
    return {str(n):list(saved.get(str(n),ALERT_TYPES)) for n in CHANNELS}


def validate_alert_types(value):
    if not isinstance(value,dict) or set(value)!={str(n) for n in CHANNELS}:
        raise BotSelectionError('Confira os tipos de alerta das quatro emissoras.')
    for keys in value.values():
        if (not isinstance(keys,list) or len(keys)>len(ALERT_TYPES)
                or any(not isinstance(k,str) or k not in ALERT_TYPES for k in keys)
                or len(keys)!=len(set(keys))):
            raise BotSelectionError('Seleção de tipos de alerta inválida.')
    return {slot:[k for k in ALERT_TYPES if k in keys] for slot,keys in value.items()}


def permitted(cfg, body):
    """Reavalia a fila após edições, inclusive avisos anteriores à migração."""
    graphic = getattr(body,'graphic',None) or {}
    selected = selection(cfg)
    if graphic.get('type')=='daily':
        return tuple(graphic.get('stations',CHANNELS)) == selected
    slot = graphic.get('slot')
    if slot is None:
        # Avisos antigos sem identificação só são seguros na seleção integral.
        return selected==CHANNELS and all(len(v)==len(ALERT_TYPES) for v in alert_types(cfg).values())
    if slot not in selected:
        return False
    if graphic.get('type')=='panel':
        return True  # Escolha própria por painel, emissora e bot.
    keys = cfg.get('alert_types',{}).get(str(slot),ALERT_TYPES)
    return alert_category(graphic) in keys


def reminder_rules(cfg):
    saved = cfg.get('reminders', {})
    return {str(n): dict(enabled=False, types=[], interval=3, ack=True, pause=True,
                         resume=30, group=True, pin=False) | saved.get(str(n), {})
            for n in CHANNELS}


def configure_reminders(req, old, cfg):
    technicians = req.pop('technicians', old.get('technicians', []))
    if (not isinstance(technicians,list) or len(technicians)>32 or
            any(not isinstance(x,str) or not re.fullmatch('[1-9][0-9]{0,15}',x) for x in technicians)):
        raise BotSelectionError('Use até 32 IDs numéricos de técnicos do Telegram.')
    if technicians:
        cfg['technicians'] = list(dict.fromkeys(technicians))
    if 'reminders' not in req and 'reminders' not in old:
        return
    rules = req.pop('reminders', old.get('reminders'))
    if not isinstance(rules,dict) or set(rules)!=set(reminder_rules({})):
        raise BotSelectionError('Confira a persistência das quatro emissoras.')
    filters = alert_types(cfg)
    for slot,rule in rules.items():
        if (not isinstance(rule,dict) or set(rule)!=set(reminder_rules({})[slot])
                or any(type(rule[k]) is not bool for k in ('enabled','ack','pause','group','pin'))
                or type(rule['interval']) is not int or not 1<=rule['interval']<=1440
                or type(rule['resume']) is not int or not 0<=rule['resume']<=1440
                or not isinstance(rule['types'],list) or len(rule['types'])>len(ALERT_TYPES)
                or any(k not in filters[slot] for k in rule['types'])
                or len(set(rule['types']))!=len(rule['types'])
                or (rule['enabled'] and not rule['types'])):
            raise BotSelectionError(f'Canal {slot} · confira os tipos persistentes e os minutos.')
    cfg['reminders'] = copy.deepcopy(rules)


def incident_snapshot(monitor):
    # Não manter a trava de aquisição durante acesso à fila, auditoria ou rede.
    cases = {}
    with monitor.lock:
        for ch in monitor.channels:
            if not ch.p['enabled']:
                continue
            for key,row in ch.incidents.rows.items():
                if row['end'] is not None:
                    continue
                blocked = (row['pending'] is not None or not ch.at
                           or (key!='sdr' and ch.error)
                           or (key not in ('rf','sdr') and ('rf' in ch.active or ch.below['rf'])))
                cases[row['event_id']] = dict(slot=ch.slot, title=station_title(ch.p),
                    port=ch.p['port'], key=key, label=row['label'], epoch=row['epoch'],
                    trigger=row['trigger'], blocked=bool(blocked))
    return cases


def reminder_keyboard(rule, token, muted=False):
    def button(text, action):
        return dict(text=text, callback_data='fm:'+token+':'+action)
    rows = []
    if muted:
        rows.append([button('🔔 Reativar notificações','on')])
    else:
        if rule['ack']:
            rows.append([button('✅ Estou ciente','ack')])
        if rule['pause']:
            rows.append([button(f'🔕 {minutes} min',str(minutes)) for minutes in (15,30,60)])
    rows.append([button('📊 Consultar status','status')])
    return dict(inline_keyboard=rows)


def reminder_summary(cases, ids, now):
    return '\n'.join('• '+ALERT_TYPES[alert_category(cases[i])]+' · '+
                     duration(max(0,int(now-cases[i]['epoch']))) for i in ids)


class Reminders:
    """Um registro compacto por destino na própria fila. Nunca enfileira repetições."""
    def __init__(self, db):
        db.execute('CREATE TABLE IF NOT EXISTS reminders(id INTEGER PRIMARY KEY, data TEXT)')
        row = db.execute('SELECT data FROM reminders WHERE id=1').fetchone()
        self.saved = row[0] if row else ''
        self.data = json.loads(self.saved) if row else dict(events={},cards={},pins=[])
        self.busy = False

    def save(self, q):
        value = json.dumps(self.data,sort_keys=True,separators=(',',':'))
        if value==self.saved or (not self.saved and not any(self.data.values())):
            return
        with sqlite3.connect(q.path) as db:
            db.execute('INSERT OR REPLACE INTO reminders VALUES(1,?)',(value,))
        self.saved = value

    def sync(self, q, cfg, cases, now):
        events, cards = self.data['events'], self.data['cards']
        selected, rules = selection(cfg), reminder_rules(cfg)
        for ident in list(events):
            c = cases.get(ident)
            if (not c or c['slot'] not in selected or not rules[str(c['slot'])]['enabled']
                    or alert_category(c) not in rules[str(c['slot'])]['types']
                    or c['title']!=events[ident]['title'] or c['port']!=events[ident]['port']):
                del events[ident]
        for ident,c in cases.items():
            rule = rules[str(c['slot'])]
            if (c['slot'] not in selected or not rule['enabled']
                    or alert_category(c) not in rule['types']):
                continue
            e = events.get(ident)
            if not e:
                # O alerta inicial já saiu da fila? Nenhum lembrete avulso.
                with sqlite3.connect(q.path) as db:
                    if not db.execute('SELECT 1 FROM notified WHERE event_id=? AND closed=0',
                                      (ident,)).fetchone():
                        continue
                    if db.execute('SELECT 1 FROM outbox WHERE report_day IS NULL LIMIT 1').fetchone():
                        continue
                e = events[ident] = dict(c, last=c['trigger'] or c['epoch'], seq=0, mute='', until=0)
            if alert_category(e)!=alert_category(c):
                e.update(mute='',until=0,token=None)
            if e['mute'] and (not rule[e['mute']] or 0<e['until']<=now):
                e.update(mute='',until=0,token=None,last=now-60*rule['interval'])
            e.update(label=c['label'])
        for token,card in list(cards.items()):
            before = list(card['ids'])
            card['ids'] = [i for i in card['ids'] if i in events and
                           events[i].get('token')==token and bool(events[i]['mute'])==card['muted']]
            if card.get('pinned') and (before!=card['ids'] or not rules[str(card['slot'])]['pin']
                                       or any(cases[i]['blocked'] for i in card['ids'])):
                self.data['pins'].append(card['mid'])
                card['pinned'] = False
            if not card['ids']:
                del cards[token]
        self.save(q)
        batches = {}
        for ident,e in events.items():
            rule = rules[str(e['slot'])]
            if not e['mute'] and not cases[ident]['blocked']:
                group = (e['slot'], '' if rule['group'] else ident)
                batches.setdefault(group,[]).append(ident)
        for (slot,_),ids in batches.items():
            rule = rules[str(slot)]
            if any(now >= events[i]['last']+60*rule['interval'] for i in ids):
                return rule,ids
        return None


class Bot:
    """Um leitor de comandos e uma fila persistente por destinatário."""
    def __init__(self, folder, token='', owner='', number=1):
        self.folder = folder
        self.monitor = None
        self.number = number
        self.path = folder/('telegram.json' if number==1 else f'telegram-{number}.json')
        self.lock = threading.Lock()
        self.signal = threading.Event()
        self.reschedule = threading.Event()
        self.wake = {k:threading.Event() for k in TARGETS}
        self.message = ''
        self.config = dict(token=token, owner=owner, chat=owner, enabled=bool(token and owner))
        if self.path.exists():
            self.config = json.loads(self.path.read_text(encoding='utf8'))
        self.queues = self.outboxes(self.config)

    def outboxes(self, cfg):
        prefix = '.fm-sentinela' if self.number==1 else f'.fm-sentinela-bot{self.number}'
        return {k:Queue(self.folder / f'{prefix}-{dest}.sqlite')
                for k,dest in destinations(cfg).items()}

    def public(self):
        c = self.config
        return dict(bot_id=self.number, reminders=reminder_rules(c), technicians=c.get('technicians',[]),
                    alert_types=alert_types(c), owner=c['owner'], chat=c['chat'], enabled=c['enabled'],
                    stations=list(selection(c)) if c['token'] or 'stations' in c else [],
                    daily_enabled=c.get('daily_enabled',False), routes=routes(c),
                    daily_time=c.get('daily_time',DEFAULT_DAILY_TIME),
                    configured=bool(c['token']), message=self.message)

    def configure(self, req, peers=()):
        if not isinstance(req,dict):
            raise ValueError('Dados inválidos.')
        req = dict(req)
        old = self.config
        explicit = 'stations' in req
        selected = req.pop('stations',list(selection(old)))
        if (not isinstance(selected,list) or len(selected)>4
                or any(type(slot) is not int or slot not in CHANNELS for slot in selected)
                or len(set(selected))!=len(selected) or (req.get('enabled') and not selected)):
            raise BotSelectionError('Selecione pelo menos uma emissora para ativar o bot.')
        filters = validate_alert_types(req.pop('alert_types')) if 'alert_types' in req else old.get('alert_types')
        options = {k:req.pop(k) for k in ('technicians','reminders') if k in req}
        fields = {'enabled','owner','chat','token'}
        timed = fields | {'daily_enabled','daily_time'}
        if not isinstance(req,dict) or set(req) not in (fields,timed,timed|{'routes'}):
            raise ValueError('Informe os dados do bot.')
        if type(req['enabled']) is not bool or any(not isinstance(req[k],str) for k in ('token','owner','chat')):
            raise ValueError('Dados do bot inválidos.')
        daily = req.get('daily_enabled',old.get('daily_enabled',False))
        hour = req.get('daily_time',old.get('daily_time',DEFAULT_DAILY_TIME))
        if (type(daily) is not bool or not isinstance(hour,str)
                or not re.fullmatch(r'(?:[01][0-9]|2[0-3]):[0-5][0-9]',hour)):
            raise ValueError('Horário inválido.')
        token = req['token'].strip() or old['token']
        owner = req['owner'].strip()
        chat = req['chat'].strip() or owner
        if token and not re.fullmatch(r'[0-9]{5,16}:[a-zA-Z0-9_-]{25,100}',token):
            raise ValueError('Formato do token inválido.')
        if ((owner and not re.fullmatch('[1-9][0-9]{0,15}',owner)) or
                (chat and chat != owner and not re.fullmatch('-[1-9][0-9]{0,15}',chat))):
            raise ValueError('Use o ID privado do proprietário e, opcionalmente, um ID de grupo negativo.')
        cfg = dict(enabled=req['enabled'],token=token,owner=owner,chat=chat,
                   daily_enabled=daily and req['enabled'],daily_time=hour)
        if filters is not None:
            cfg['alert_types'] = filters
        configure_reminders(options,old,cfg)
        if explicit or 'stations' in old:
            cfg['stations'] = sorted(selected)
        if cfg['enabled'] and token:
            for peer in peers:
                other = peer.config
                if (peer is not self and other['enabled'] and
                        other['token'].partition(':')[0]==token.partition(':')[0]):
                    raise BotSelectionError('Este bot já está ativo em outra posição. Use um bot diferente.')
        if 'routes' in req:
            selected = req['routes']
            if not isinstance(selected,dict) or set(selected) != {'alerts','reports'}:
                raise ValueError('Destinos inválidos.')
            for items in selected.values():
                if (not isinstance(items,list) or any(not isinstance(k,str) or k not in TARGETS for k in items)
                        or len(items) != len(set(items)) or ('group' in items and chat==owner)):
                    raise ValueError('Destinos inválidos.')
            cfg['routes'] = selected
        elif 'routes' in old and old['chat']==chat and old['owner']==owner:
            cfg['routes'] = old['routes']
        if cfg['enabled'] and (not owner or not token or not destinations(cfg)
                               or (daily and not routes(cfg)['reports'])):
            raise ValueError('Confira o proprietário, o token e os destinos.')
        # A validação de rede não segura a trava usada pela aquisição.
        current = destinations(cfg)
        previous = destinations(old)
        same_bot = old['enabled'] and token==old['token']
        new_chats = [dest for k,dest in current.items() if not same_bot or previous.get(k)!=dest]
        if new_chats:
            tg_api(token,'getMe')
            for dest in new_chats:
                tg_api(token,'getChat',chat_id=dest)
        reports = destinations(cfg,'reports')
        if reports:
            now = brasilia_now()
            first = (now.date()+dt.timedelta(days=int(now.strftime('%H:%M')>hour))).isoformat()
            was = destinations(old,'reports')
            cfg['report_from'] = {
                k: (first_day(old,k) or first) if was.get(k)==dest and old.get('daily_time')==hour else first
                for k,dest in reports.items()}
            cfg['daily_from'] = cfg['report_from'].get('group',cfg['report_from'].get('private'))
        with self.lock:
            queues = self.outboxes(cfg)
            alerts = destinations(cfg,'alerts')
            # Falha na gravação não deve descartar avisos da configuração anterior.
            write_json(self.path,cfg)
            replaced = old['token'].partition(':')[0]!=token.partition(':')[0]
            self.retire(old,cfg)
            known = {previous[k]:q for k,q in self.queues.items()}
            known.update({current[k]:q for k,q in queues.items()})
            for dest,q in known.items():
                try:
                    if replaced or dest not in reports.values() or selection(old)!=selection(cfg):
                        q.cancel_reports()
                    if replaced or dest not in alerts.values():
                        q.cancel_alerts()
                except sqlite3.Error as exc:
                    print('Falha ao limpar fila do Telegram',type(exc).__name__,flush=True)
            self.queues = queues
            self.message = 'Configuração salva.' if queues else 'Envio desativado.'
            self.config = cfg
            self.signal.set()
            self.reschedule.set()
            for event in self.wake.values():
                event.set()
        return self.public()

    def retire(self,old,cfg):
        # Desafixar apenas os próprios avisos, mesmo ao trocar o grupo.
        for key,dest in destinations(old,'alerts').items():
            if (cfg['token'].partition(':')[0]==old['token'].partition(':')[0]
                    and destinations(cfg,'alerts').get(key)==dest):
                continue
            state = self.queues[key].rem.data
            ids = state['pins']+[c['mid'] for c in state['cards'].values() if c.get('pinned')]
            for mid in set(ids):
                threading.Thread(target=self.change_pin,args=(key,old,dest,mid,False),daemon=True).start()

    def unlink(self, cfg):
        # Travas de edição e do bot já adquiridas. Não revalidar tokens pela rede.
        self.retire(self.config,cfg)
        self.config = cfg
        for q in self.queues.values():
            try:
                q.cancel_reports()
                if not cfg['stations']:
                    q.cancel_alerts()
            except sqlite3.Error as exc:
                print('Falha ao limpar fila',type(exc).__name__,flush=True)
        if not cfg['stations']:
            self.queues = {}
        self.message = 'Vínculos atualizados.' if cfg['stations'] else 'Desativado por falta de canais.'
        self.signal.set()
        self.reschedule.set()
        for event in self.wake.values():
            event.set()

    def enqueue(self, keys, body, day=None):
        added = False
        for k in keys:
            try:
                if self.queues[k].put(body,report_day=day,allowed=lambda item:permitted(self.config,item)):
                    self.wake[k].set()
                    added = True
            except (OSError,sqlite3.Error) as exc:
                print('Falha na fila do Telegram',TARGETS[k],type(exc).__name__,flush=True)
        return added

    def schedule_once(self, monitor, now):
        """Registra no máximo um relatório por data local e destino."""
        today = now.date().isoformat()
        with self.lock:
            c = self.config
            if not c.get('daily_enabled') or now.strftime('%H:%M')<c['daily_time']:
                return False
            due = [k for k in destinations(c,'reports')
                   if today>=first_day(c,k) and today>self.queues[k].last_day]
        if not due:
            return False
        selected = selection(c)
        notice = monitor.daily(1) if selected==CHANNELS else monitor.daily(1,selected)
        if not isinstance(notice,Notice):
            return False
        if selected!=CHANNELS:
            followups = getattr(notice,'followups',())
            notice = Notice(str(notice),dict(notice.graphic or {},type='daily',stations=list(selected)))
            notice.followups = followups
        with self.lock:
            return self.config is c and self.enqueue(due,notice,today)

    def schedule(self, monitor):
        while True:
            self.reschedule.clear()
            try:
                self.schedule_once(monitor,brasilia_now())
            except (OSError,sqlite3.Error) as exc:
                print('Relatório diário pendente:',type(exc).__name__,flush=True)
            self.reschedule.wait(5 if self.config.get('daily_enabled') else None)

    def test(self):
        c = self.config
        if not c['enabled']:
            raise ValueError('Ative e salve o bot antes de testar.')
        status = {}
        for k,dest in destinations(c).items():
            try:
                deliver(c['token'],dest, '✅ FM Sentinela  ·  Teste de alertas\n'
                        +stamp()+'\n\n🔔 Canal de notificações conectado.\n'
                        'Consultas no privado do proprietário · /status e /falhas', k=='private')
                status[k] = True
            except (OSError,ValueError):
                status[k] = False
        return dict(tests=status)

    def emit(self, body):
        with self.lock:
            graphic = getattr(body,'graphic',None) or {}
            # Uma mudança de gravidade pode ter ocorrido desde o primeiro envio.
            recovery = graphic.get('recovered') and graphic.get('event_id')
            if self.queues and (recovery or permitted(self.config,body)):
                self.enqueue(destinations(self.config,'alerts'),body)

    def flush(self, key):
        with self.lock:
            cfg = self.config
            q = self.queues.get(key)
        if not q:
            return False
        dest = destinations(cfg)[key]

        def send(text):
            if self.config is not cfg:
                raise InterruptedError()
            deliver(cfg['token'],dest,text,key=='private')

        def allowed(body):
            g = getattr(body,'graphic',None) or {}
            if g.get('type')=='panel' and not (self.monitor and self.monitor.panels
                    and self.monitor.panels.allows(g,self.number)):
                return False
            return permitted(cfg,body)
        return q.flush(send, alerts=key in destinations(cfg,'alerts'),
                       reports=key in destinations(cfg,'reports'),allowed=allowed)

    def reminder_audit(self, key, detail, actor='(sistema)', result='Sucesso'):
        if self.monitor and self.monitor.audit:
            self.monitor.audit.record(actor,'','Telegram',result,
                f'Bot {self.number} · {TARGETS[key]} · '+detail)

    def restore(self, monitor):
        """Recupera apenas ocorrências abertas da mesma sintonia e porta."""
        self.monitor = monitor
        for key in destinations(self.config,'alerts'):
            q = self.queues[key]
            with sqlite3.connect(q.path) as db:
                for ident,e in q.rem.data['events'].items():
                    slot = e['slot']
                    if slot not in selection(self.config) or slot>len(monitor.channels):
                        continue
                    ch = monitor.channels[slot-1]
                    k = e['key']
                    if (not ch.p['enabled'] or ch.p['port']!=e['port'] or station_title(ch.p)!=e['title']
                            or k in ch.incidents.rows or not reminder_rules(self.config)[str(slot)]['enabled']
                            or not db.execute('SELECT 1 FROM notified WHERE event_id=? AND closed=0',
                                              (ident,)).fetchone()):
                        continue
                    age = max(0,time.time()-e['epoch'])
                    ch.incidents.begin(k,e['label'],(time.monotonic()-age,e['epoch']),e['trigger'])
                    ch.incidents.rows[k].update(event_id=ident,timed=k!='sdr')
                    if k=='sdr':
                        ch.error = e['label']
                    else:
                        ch.active[k] = e['label']
                    # ch.at continua vazio até a primeira leitura real.

    def tick(self, key):
        cfg = self.config
        dest = destinations(cfg,'alerts').get(key)
        if dest is None:
            return False
        q = self.queues.get(key)
        if not q or not (any(r['enabled'] for r in cfg.get('reminders',{}).values())
                         or any(q.rem.data.values())):
            return False
        rem = q.rem
        with self.lock:
            if self.config is not cfg or rem.busy:
                return True
            rem.busy = True
        try:
            # A fila normal tem prioridade inclusive na volta da internet.
            for _ in range(20):
                cases = incident_snapshot(self.monitor)
                now = time.time()
                with self.lock:
                    if self.config is not cfg or self.wake[key].is_set():
                        break
                    batch = rem.sync(q,cfg,cases,now)
                    pins = list(rem.data['pins'])
                    if not batch and not pins:
                        break
                if pins:
                    for mid in pins:
                        self.change_pin(key,cfg,dest,mid,False)
                    with self.lock:
                        if self.config is not cfg:
                            break
                        rem.data['pins'] = rem.data['pins'][len(pins):]
                        rem.save(q)
                    continue
                rule,ids = batch
                with self.lock:
                    events = rem.data['events']
                    if (self.config is not cfg or self.wake[key].is_set()
                            or any(i not in events or events[i]['mute'] for i in ids)):
                        break
                    previous = {i:events[i].get('token') for i in ids}
                    slot = cases[ids[0]]['slot']
                    seq = 1+max(events[i]['seq'] for i in ids)
                title = cases[ids[0]]['title']
                token = secrets.token_hex(12)
                text = (f'🚨 NOTIFICAÇÃO PERSISTENTE · {seq}\n📻 {title}\n\n'
                        +reminder_summary(cases,ids,now)
                        +f'\n\nPróximo aviso em {rule["interval"]} min se a falha continuar.')
                msg = tg_api(cfg['token'],'sendMessage',chat_id=dest,text=text,
                             disable_notification=False,reply_markup=reminder_keyboard(rule,token))
                mid = msg['message_id']
                with self.lock:
                    if self.config is not cfg:
                        break
                    # Preservar uma ação ou recuperação ocorrida durante a chamada de rede.
                    if any(i not in events or events[i].get('token')!=previous[i] for i in ids):
                        break
                    cards = rem.data['cards']
                    cards[token] = dict(ids=ids,slot=slot,mid=mid,muted=False,title=title)
                    for i in ids:
                        events[i].update(last=time.time(),seq=seq,token=token)
                    rem.save(q)
                self.reminder_audit(key,f'{title} · Lembrete {seq} · '+reminder_summary(cases,ids,now))
                if rule['pin'] and self.change_pin(key,cfg,dest,mid,True):
                    with self.lock:
                        if self.config is cfg and token in cards:
                            cards[token]['pinned'] = True
                            rem.save(q)
                            continue
                    self.change_pin(key,cfg,dest,mid,False)
        finally:
            with self.lock:
                rem.busy = False
        return True

    def change_pin(self,key,cfg,dest,mid,pin):
        try:
            tg_api(cfg['token'],'pinChatMessage' if pin else 'unpinChatMessage',
                   chat_id=dest,message_id=mid,**({'disable_notification':True} if pin else {}))
            return True
        except (ValueError,OSError):
            self.reminder_audit(key,('Fixar' if pin else 'Desafixar')+' lembrete · confira permissões',result='Falha')
            return False

    def callback(self, cfg, query):
        msg = query.get('message',{})
        dest = msg.get('chat',{}).get('id')
        who = query.get('from',{})
        user = str(who.get('id',''))
        key = next((k for k,d in destinations(cfg,'alerts').items() if d==dest),None)
        token, action = '', ''
        match = re.fullmatch(r'fm:([a-f0-9]{24}):(ack|15|30|60|on|status)',query.get('data',''))
        if match:
            token,action = match.groups()
        answer, edit = 'Aviso expirado. Use a mensagem mais recente.', None
        authorized = key and (user==cfg['owner'] or (key=='group' and user in cfg.get('technicians',[])))
        actor = ' '.join((who.get('first_name','')+' '+who.get('last_name','')).split())[:48] or 'Técnico'
        audit = None
        if not authorized:
            answer = 'Somente o proprietário ou um técnico autorizado pode usar este botão.'
            if key:
                self.reminder_audit(key,'Ação no lembrete',actor+' · '+user,'Negado')
        elif match:
            cases = incident_snapshot(self.monitor)
            now = time.time()
            with self.lock:
                if self.config is not cfg:
                    return
                q = self.queues[key]
                rem = q.rem
                rem.sync(q,cfg,cases,now)
                cards, events = rem.data['cards'], rem.data['events']
                card = cards.get(token)
                if card and card['mid']==msg.get('message_id'):
                    rule = reminder_rules(cfg)[str(card['slot'])]
                    ids = card['ids']
                    title = card['title']
                    if not any(not cases[i]['blocked'] for i in ids) and action not in ('on','status'):
                        answer = 'Aguardando leitura válida.'
                    elif action=='status':
                        live = [i for i in events if events[i]['slot']==card['slot'] and not cases[i]['blocked']]
                        answer = (title+'\n'+(reminder_summary(cases,live,now) or 'Aguardando leitura válida.'))[:190]
                    elif ((action=='on' and card['muted']) or
                          (not card['muted'] and ((action=='ack' and rule['ack']) or
                            (action.isdigit() and rule['pause'])))):
                        mode = '' if action=='on' else 'ack' if action=='ack' else 'pause'
                        minutes = int(action) if mode=='pause' else rule['resume'] if mode else 0
                        until = now+60*minutes if minutes else 0
                        answer = {'ack':'✅ Ciente','pause':'🔕 Lembretes pausados','':'🔔 Lembretes reativados'}[mode]
                        if mode:
                            answer += ' até '+stamp(until) if until else ' até normalizar'
                        if mode:
                            ids = [i for i in ids if not cases[i]['blocked']]
                        new = secrets.token_hex(12)
                        for i in ids:
                            events[i].update(mute=mode,until=until,token=new,last=now if not mode else events[i]['last'])
                        cards[new] = dict(cards.pop(token),ids=ids,muted=bool(mode))
                        rem.save(q)
                        self.wake[key].set()
                        audit = title+' · '+answer+'\n'+reminder_summary(cases,ids,now)
                        edit = dict(chat_id=dest,message_id=card['mid'],
                            text=f'{answer}\n{actor} · {stamp(now)}\n📻 {title}\n\n'+reminder_summary(cases,ids,now)
                                 +'\n\nO monitoramento continua ativo.',
                            reply_markup=reminder_keyboard(rule,new,bool(mode)))
        if audit:
            self.reminder_audit(key,audit,actor+' · '+user)
        with contextlib.suppress(ValueError,OSError):
            tg_api(cfg['token'],'answerCallbackQuery',callback_query_id=query['id'],text=answer,show_alert=True)
        if edit:
            try:
                tg_api(cfg['token'],'editMessageText',**edit)
            except (ValueError,OSError):
                self.reminder_audit(key,'Falha ao atualizar a mensagem de reconhecimento',result='Falha')

    def sender(self, key):
        # Um chat lento ou bloqueado não impede a entrega no outro.
        event = self.wake[key]
        while True:
            event.clear()
            try:
                if self.flush(key):
                    continue
                event.wait(2 if self.tick(key) else None)
            except Exception as exc:
                print('Envio pendente',TARGETS[key],type(exc).__name__,flush=True)
                event.wait(15)

    def watch(self, monitor):
        for key in TARGETS:
            threading.Thread(target=self.sender,args=(key,),daemon=True).start()
        offset, token = 0, None
        while True:
            self.signal.clear()
            c = self.config
            if not c['enabled']:
                self.signal.wait()
                continue
            if token != c['token']:
                token, offset = c['token'], 0
            try:
                offset = telegram(monitor, token, int(c['owner']), offset, lambda:self.config is c, selection(c),
                                  lambda query:self.callback(c,query))
                if self.config is c:
                    self.message = 'Conectado ao Telegram.'
            except Exception as exc:
                print('Telegram indisponível:',type(exc).__name__,flush=True)
                if self.config is c:
                    self.message = 'Falha de comunicação. Nova tentativa em 15 s.'
                    self.signal.wait(15)


class Bots:
    """Cada posição tem token, destinos, persistência e leitores independentes."""
    def __init__(self, folder, token='', owner=''):
        self.items = [Bot(folder,token,owner)] + [Bot(folder,number=n) for n in range(2,5)]
        self.edits = threading.Lock()

    def public(self):
        return [bot.public() for bot in self.items]

    def select(self, req):
        if not isinstance(req,dict):
            raise ValueError('Pedido inválido.')
        number = req.get('bot_id',1)
        if type(number) is not int or not 1<=number<=len(self.items):
            raise BotSelectionError('Escolha um bot de 1 a 4.')
        return self.items[number-1]

    def configure(self, req):
        with self.edits:
            bot = self.select(req)
            data = dict(req)
            if 'bot_id' in data and 'stations' not in data:
                raise BotSelectionError('Indique as emissoras deste bot.')
            data.pop('bot_id',None)
            before = bot.config
            result = bot.configure(data,self.items)
            return result, f'Bot {bot.number} · '+bot_detail(before,bot.config)

    def emit(self, notice):
        slot = (getattr(notice,'graphic',None) or {}).get('slot')
        if type(slot) is not int or slot not in CHANNELS:
            return
        for bot in self.items:
            graphic = notice.graphic
            if graphic.get('type')=='panel' and bot.number not in graphic['bots']:
                continue
            if bot.config['enabled'] and slot in selection(bot.config):
                bot.emit(notice)

    def marks(self, ident):
        result = []
        for bot in self.items:
            for key,q in bot.queues.items():
                e = q.rem.data['events'].get(ident)
                if e and e['mute'] and (not e['until'] or e['until']>time.time()):
                    result.append(dict(bot=bot.number,target=key,mode=e['mute']))
        return result

    def start(self, monitor):
        for bot in self.items:
            bot.restore(monitor)
        for bot in self.items:
            for target in (bot.watch,bot.schedule):
                threading.Thread(target=target,args=(monitor,),daemon=True).start()


def telegram(monitor, token, owner, offset=0, active=lambda:True, stations=None, callback=None):
    """Respostas aos comandos vão exclusivamente ao proprietário no privado."""
    updates = tg_api(token,'getUpdates',offset=offset,timeout=4,allowed_updates=['message','callback_query'])
    for u in updates:
        if not active():
            break
        offset = u['update_id'] + 1
        if 'callback_query' in u and callback:
            callback(u['callback_query'])
            continue
        msg = u.get('message', {})
        if (msg.get('chat', {}).get('id') == owner and
                msg.get('from', {}).get('id') == owner and
                msg.get('chat', {}).get('type') == 'private' and
                msg.get('text', '').startswith('/')):
            parts = msg['text'].split()
            parts[0] = parts[0].split('@')[0].lower()
            text = ' '.join(parts)
            result = monitor.command(text) if stations is None else monitor.command(text,stations)
            if active():
                deliver(token,owner,result,True)
    return offset


AUDIT_ROUTES = {
    '/api/logs.pdf':'Exportação PDF', '/api/audit.pdf':'Exportação PDF',
    '/modulacao':'Modulação', '/settings/modulation':'Modulação',
    '/':'Monitor', '/logs':'Logs', '/analiticos':'Dados analíticos', '/login':'Login',
    '/settings/panels':'Painéis', '/settings/recordings':'Gravações', '/api/recording':'Escuta',
    '/settings/hdmi':'HDMI', '/limits':'Limites', '/receivers':'Receptores', '/viewers':'Usuários',
    '/telegram':'Telegram', '/telegram/test':'Teste do bot', '/update/check':'Verificação',
    '/update/install':'Instalação', '/update/rollback':'Reversão', '/api/audit':'Auditoria',
    '/settings':'Configurações', '/configuracoes':'Configurações', '/atualizacoes':'Atualizações',
    '/updates':'Atualizações', '/api/audio/1':'Escuta', '/api/audio/2':'Escuta', '/api/audio/3':'Escuta', '/api/audio/4':'Escuta', '/logout':'Logout'
}


def changes_detail(before, after):
    def value(v):
        if type(v) is bool:
            return 'ativo' if v else 'inativo'
        return str(v).replace('.', ',') if isinstance(v, float) else str(v)

    lines = []
    for number, (a,b) in enumerate(zip(before, after), 1):
        fields = [('Monitoramento','enabled',''), ('Porta USB','port',''), ('Emissora','name',''), ('Frequência','mhz',' MHz'), ('Ganho','gain',' dB'),
                  ('AGC','agc',''), ('Correção','ppm',' ppm'), ('Janela RDS','window',' s')]
        edits = [f'{label} · {value(a[k])} → {value(b[k])}{suffix}'
                 for label,k,suffix in fields if a[k] != b[k]]
        for key in LABELS:
            for group,what,suffix in [('limits','limite',unit(key)),('delays','tempo','s')]:
                x,y = a[group][key],b[group][key]
                if x != y:
                    edits.append(f'{NAMES[key]} · {what} {x} → {y} {suffix}')
        if edits:
            lines.append(f"Canal {number:02} · {b['name']}")
            lines.extend(edits)
    return '\n'.join(lines) or 'Salvo sem alterações'


def bot_detail(a, b):
    lines = []
    if selection(a)!=selection(b):
        lines.append('Canais · '+(', '.join(map(str,selection(b))) or 'nenhum'))
    if a.get('technicians',[])!=b.get('technicians',[]):
        lines.append('Técnicos autorizados alterados')
    prior = reminder_rules(a)
    for slot,r in reminder_rules(b).items():
        if prior[slot]!=r:
            desc = f"a cada {r['interval']} min · "+', '.join(ALERT_TYPES[k] for k in r['types'])
            if r['enabled']:
                options = [('ack','ciência'),('pause','pausa'),('group','agrupar'),('pin','fixar')]
                desc += ' · '+', '.join(label for k,label in options if r[k])
                if r['ack']:
                    desc += f" · retorno em {r['resume']} min" if r['resume'] else ' · até normalizar'
            lines.append(f'Canal {slot} · Persistência '+(desc if r['enabled'] else 'desativada'))
    old_types, new_types = alert_types(a), alert_types(b)
    for slot,keys in new_types.items():
        if keys!=old_types[slot]:
            lines.append(f'Canal {slot} · '+(', '.join(ALERT_TYPES[k] for k in keys) or 'sem alertas'))
    for k,label in [('enabled','Alertas'), ('daily_enabled','Relatório diário')]:
        if a.get(k,False) != b.get(k,False):
            lines.append(label+(' · desativado → ativo' if b[k] else ' · ativo → desativado'))
    if a.get('daily_time',DEFAULT_DAILY_TIME) != b['daily_time']:
        lines.append(f"Horário · {a.get('daily_time',DEFAULT_DAILY_TIME)} → {b['daily_time']}")
    for kind,label in [('alerts','Alertas'),('reports','Relatório')]:
        for k,target in TARGETS.items():
            if (k in routes(a)[kind]) != (k in routes(b)[kind]):
                lines.append(label+' · '+target+(' ativado' if k in routes(b)[kind] else ' desativado'))
    for k,label in [('owner','Proprietário'), ('chat','Destino'), ('token','Token')]:
        if a[k] != b[k]:
            lines.append(label+' alterado')
    return '\n'.join(lines) or 'Salvo sem alterações'


def handler(monitor, password, box=None, display=False):
    can_listen = bool(not display and password and monitor.live)
    viewers = monitor.viewers if password and not display else None
    sessions = Sessions(password, viewers, monitor.audit) if password and not display else None
    panel, _, modulation_page = (ROOT/'painel.html').read_bytes().partition(b'<!-- FM-MODULATION -->')
    panel = panel.replace(b'data-api="off"', b'data-api="on"')
    if not modulation_page:
        modulation_page = (ROOT/'modulacao.html').read_bytes()
    listener = panel.split(b'// BEGIN LISTEN',1)[1].split(b'// END LISTEN',1)[0]
    modulation_page = modulation_page.replace(b'// SHARED LISTEN',listener)
    if display:
        panel = panel.replace(b'data-display="off"', b'data-display="on"')
    readonly = panel.replace(b'data-display="off"', b'data-display="off" data-viewer="on"')
    if not display:
        # As páginas compartilham o pacote aceito pelo atualizador instalado.
        source = (ROOT/'admin.html').read_bytes()
        admin, _, templates = source.partition(b'<template id="login">')
        admin += b'</body></html>'
        login = templates.partition(b'</template>')[0]
        account = templates.partition(b'<template id="account">')[2].partition(b'</template>')[0]

    export_lock = threading.BoundedSemaphore(1)

    class Panel(BaseHTTPRequestHandler):
        session_store = sessions

        def record(self, action, detail, result='Sucesso'):
            if self.session and monitor.audit:
                monitor.audit.record(self.session['actor'], self.client_address[0], action,
                                     result, detail, self.session['ref'])

        def setup(self):
            self.request.settimeout(8)
            super().setup()


        def log_message(self, *args):
            pass

        def reply(self, code, body, mime='application/json', cookie=None, location=None):
            route = self.path.partition('?')[0]
            if (sessions and not self.session and route in AUDIT_ROUTES and
                    (code in (401,403) or (code == 400 and route == '/login'))):
                sessions.rejected(self.client_address[0], AUDIT_ROUTES[route])
            if code >= 400 and self.session and route in AUDIT_ROUTES:
                action = AUDIT_ROUTES[route]
                if code == 403:
                    self.record('Acesso', action+' · Permissão negada ou aba desatualizada', 'Negado')
                elif self.command == 'POST' or action == 'Escuta':
                    self.record(action, f'Operação não concluída · HTTP {code}', 'Falha')
            self.send_response(code)
            if cookie:
                self.send_header('Set-Cookie',cookie)
            if location:
                self.send_header('Location',location)
            if self.session:
                self.send_header('X-FM-Remaining',str(self.remaining()))
            self.send_header('Content-Type', mime if mime.startswith(('audio/','image/')) else mime+'; charset=utf-8')
            self.send_header('Content-Length', str(len(body)))
            self.send_header('X-Frame-Options', 'DENY')
            self.send_header('Cache-Control','no-store')
            self.send_header('Referrer-Policy','no-referrer')
            self.send_header('X-Content-Type-Options','nosniff')
            self.send_header('Content-Security-Policy', "default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; media-src 'self' blob:; base-uri 'none'; form-action 'none'; frame-ancestors 'none'")
            self.end_headers()
            self.wfile.write(body)

        session = None
        scope = None

        def cookie_name(self):
            return '__Host-fm' if isinstance(self.request, ssl.SSLSocket) else 'fm_session'

        def cookie(self, token):
            value = f'{self.cookie_name()}={token}; Path=/; HttpOnly; SameSite=Strict'
            if isinstance(self.request, ssl.SSLSocket):
                value += '; Secure'
            return value if token else value+'; Max-Age=0'

        def token(self):
            try:
                item = SimpleCookie(self.headers.get('Cookie','')).get(self.cookie_name())
                return item.value if item else ''
            except CookieError:
                return ''

        def login(self):
            try:
                size = int(self.headers.get('Content-Length',0))
                if not 0 < size <= 8192:
                    raise ValueError()
                data = json.loads(self.rfile.read(size))
                if (not isinstance(data, dict) or set(data) != {'name','password'}
                        or not isinstance(data['name'], str) or not isinstance(data['password'], str)):
                    raise ValueError()
                secret = data['password'].encode()
            except (ValueError, RecursionError):
                return self.reply(400,b'{}')
            status, token = sessions.login(data['name'],secret,self.client_address[0],self.token())
            if token:
                return self.reply(200,b'{}',cookie=self.cookie(token))
            self.reply(status,b'{}')

        def allowed(self):
            self.viewer = None
            if not sessions:
                return True
            self.sid = self.token()
            self.session = sessions.get(self.sid)
            if not self.session:
                if self.command == 'GET' and self.path.partition('?')[0] in WEB_PAGES:
                    self.reply(303,b'',location='/login')
                else:
                    self.reply(401,b'{}')
                return False
            # Impede que uma aba antiga envie alterações com a conta de outra sessão.
            page = self.headers.get('X-FM-Session')
            if page != self.session['page'] and (page is not None or self.command == 'POST'):
                self.reply(403,b'{}')
                return False
            self.viewer = self.session['viewer']
            self.scope = self.viewer[1].get('scope') if self.viewer else None
            return True

        def page(self, body):
            if self.session:
                name = self.viewer[0] if self.viewer else 'fm'
                controls = account.replace(b'@USER@', html.escape(name).encode())
                controls = controls.replace(b'@PAGE@', self.session['page'].encode())
                controls = controls.replace(b'@IDLE@', str(self.remaining()).encode())
                body = body.replace(b'</header>',controls+b'</header>',1)
            self.reply(200,body,'text/html')

        def remaining(self):
            return max(0, int((self.session['until']-time.monotonic())*1000))

        def listen(self, index):
            if self.headers.get('X-FM-Panel') != '1':
                return self.reply(403, b'{}')
            with monitor.lock:
                if index >= len(monitor.channels) or not monitor.channels[index].p['enabled']:
                    return self.reply(404,b'{}')
                if self.scope is not None and station_keys(monitor.rows)[index] not in self.scope:
                    return self.reply(403,b'{}')
                c = monitor.channels[index]
                audio = c.audio
                sync = self.headers.get('X-FM-Audio') == 'FM41'
                listener = audio.subscribe(sync=sync) if c.m and not c.error else None
            if listener is None:
                return self.reply(503, b'{}')
            try:
                self.record('Escuta', f'Início · Canal {index+1:02}')
                self.request.settimeout(2)
                self.close_connection = True
                self.send_response(200)
                if sync:
                    self.send_header('X-FM-Audio','FM41')
                    self.send_header('X-Accel-Buffering','no')
                self.send_header('Content-Type', 'application/octet-stream')
                self.send_header('Cache-Control', 'private, no-store, no-transform')
                self.send_header('Cross-Origin-Resource-Policy', 'same-origin')
                self.send_header('X-Content-Type-Options', 'nosniff')
                self.send_header('Connection', 'close')
                self.end_headers()
                while (packet := listener.get(timeout=3)) is not None:
                    if sessions and not sessions.get(self.sid):
                        break
                    if self.scope is not None and station_keys(monitor.rows)[index] not in self.scope:
                        break
                    self.wfile.write(packet)
            except (OSError, queue.Empty):
                pass
            finally:
                audio.unsubscribe(listener)
                self.record('Escuta', f'Fim · Canal {index+1:02}')

        def export_pdf(self,query,audit):
            store = monitor.audit if audit else monitor.history
            action = 'Auditoria' if audit else 'Eventos de RF'
            if not store or (audit and (not sessions or self.viewer)):
                return self.reply(403,b'{}')
            try:
                params = dict(parse_qsl(query,max_num_fields=8))
                keys = {'actor','action','result'} if audit else {'station','metric','kind'}
                if (params.keys()-keys-{'order','hours'} or params.get('order','desc') not in ('asc','desc')
                        or int(params.get('hours','24')) not in appliance.PERIODS
                        or any(len(v)>160 for v in params.values())):
                    raise ValueError()
            except (ValueError,OverflowError):
                return self.reply(400,b'{}')
            if not export_lock.acquire(blocking=False):
                return self.reply(429,b'{}')
            try:
                with tempfile.TemporaryDirectory(prefix='fm-pdf-') as tmp:
                    path = Path(tmp)/'report.pdf'
                    with monitor.lock:
                        now,_,active = monitor.incident_snapshot()
                        tick = time.monotonic()
                        current = {r['event_id'][:10].upper():elapsed(r,tick) for c in monitor.channels
                                   for r in c.incidents.rows.values() if r['end'] is None}
                    with contextlib.closing(LogPDF(path,params,now,audit,monitor.live)) as pdf:
                        if audit:
                            # A auditoria não usa WAL. Liberar o diário antes de desenhar.
                            snapshot = appliance.Audit(Path(tmp)/'audit.db')
                            with store.connection() as src, snapshot.connection() as dst:
                                src.backup(dst)
                            snapshot.dropped = store.dropped
                            count = snapshot.read(params,now,report=pdf.draw)
                        else:
                            pdf.active = current
                            count = store.read('/api/logs',params,now,active,report=pdf.draw,scope=self.scope)
                    if sessions and not sessions.get(self.sid):
                        return self.reply(401,b'{}')
                    name = 'sentinela-'+('auditoria' if audit else 'eventos')+pdf_date(now,'-%Y%m%d-%H%M%S.pdf')
                    self.record('Exportação PDF',f'{action} · {pdf.ref} · {count} registros · {pdf.period}')
                    self.send_response(200)
                    self.send_header('Content-Type','application/pdf')
                    self.send_header('Content-Disposition',f'attachment; filename="{name}"')
                    self.send_header('Content-Length',str(path.stat().st_size))
                    self.send_header('Cache-Control','private, no-store')
                    self.send_header('X-Content-Type-Options','nosniff')
                    self.send_header('X-Frame-Options','DENY')
                    if self.session:
                        self.send_header('X-FM-Remaining',str(self.remaining()))
                    self.end_headers()
                    with path.open('rb') as stream:
                        with contextlib.suppress(OSError):
                            shutil.copyfileobj(stream,self.wfile,65536)
            except (ValueError,OverflowError):
                return self.reply(400,b'{}')
            except PermissionError:
                return self.reply(403,b'{}')
            except (OSError,sqlite3.Error,AttributeError):
                self.record('Exportação PDF',action,'Falha')
                return self.reply(503,b'{}')
            finally:
                export_lock.release()

        def do_GET(self):
            if sessions and self.path.partition('?')[0] == '/login':
                if sessions.get(self.token()):
                    return self.reply(303,b'',location='/')
                return self.reply(200,login,'text/html')
            if not self.allowed():
                return
            route, _, query = self.path.partition('?')
            if self.viewer and route not in ('/', '/modulacao','/api/modulation','/api/rds2','/state', '/analiticos', '/logs', '/thermal',
                                             '/api/series', '/api/logs', '/api/logs.pdf', '/api/recording', '/api/audio/1', '/api/audio/2', '/api/audio/3', '/api/audio/4'):
                return self.reply(403, 'Acesso exclusivo do administrador.'.encode(), 'text/plain')
            if not display and route=='/api/rds2':
                try:
                    params = dict(parse_qsl(query,max_num_fields=2))
                    image = monitor.rds_image(int(params['slot']),params['id'],self.scope)
                except (KeyError,ValueError):
                    return self.reply(400,b'{}')
                if not image:
                    return self.reply(404,b'{}')
                return self.reply(200,image[1],image[0])
            if not display and route=='/api/modulation':
                try:
                    params = dict(parse_qsl(query,max_num_fields=2))
                    slot = params.get('slot','0')
                    after = int(params['after']) if 'after' in params else None
                    stereo = int(params['stereo']) if 'stereo' in params else None
                    if slot!='multi':
                        slot = int(slot)
                except ValueError:
                    return self.reply(400,b'{}')
                data = (monitor.multichannel_view(self.scope) if slot=='multi'
                        else monitor.modulation_view(slot,self.scope,after,stereo,params.get('rds')=='1'))
                if self.viewer:
                    data.pop('identity',None)
                data.update(read_only=bool(self.viewer),can_listen=can_listen,
                            update_tag=getattr(box,'update_tag',None))
                return self.reply(200,json.dumps(data,allow_nan=False,separators=(',',':')).encode())
            if can_listen and monitor.clips and route=='/api/recording':
                if self.headers.get('X-FM-Panel')!='1':
                    return self.reply(403,b'{}')
                try:
                    name = dict(parse_qsl(query,max_num_fields=1))['file']
                    if self.scope is not None:
                        match = CLIP_NAME.fullmatch(name)
                        if not match or not monitor.history or not monitor.history.allows_clip(
                                match[1]+'-'+match[2],self.scope):
                            return self.reply(404,b'{}')
                    body = monitor.clips.read(name)
                except sqlite3.Error:
                    return self.reply(503,b'{}')
                except (OSError,KeyError,ValueError):
                    return self.reply(404,b'{}')
                self.record('Escuta','Gravação · '+name)
                return self.reply(200,body,'audio/mpeg' if name.endswith('.mp3') else 'audio/wav')
            if not display and route in ('/api/logs.pdf','/api/audit.pdf'):
                return self.export_pdf(query,route=='/api/audit.pdf')
            if sessions and not self.viewer and route == '/api/audit' and monitor.audit:
                try:
                    params = dict(parse_qsl(query, max_num_fields=8))
                    data = monitor.audit.read(params, int(time.time()))
                except (ValueError, OverflowError):
                    return self.reply(400,b'{}')
                except sqlite3.Error:
                    return self.reply(503,b'{}')
                data['live'] = monitor.live
                return self.reply(200, json.dumps(data).encode())
            if can_listen and self.path in ('/api/audio/1', '/api/audio/2', '/api/audio/3', '/api/audio/4'):
                return self.listen(int(route[-1])-1)
            if not display and route in ('/api/series','/api/logs'):
                archive = monitor.history
                if not archive or not archive.readers.acquire(blocking=False):
                    return self.reply(503, b'{}')
                try:
                    params = dict(parse_qsl(query, max_num_fields=8))
                    if route=='/api/logs' and params.get('station','0')!='0':
                        with monitor.lock:
                            now,_,ongoing = monitor.incident_snapshot()
                        data = archive.read(route, params, now, ongoing, scope=self.scope)
                    else:
                        data = archive.read(route, params, int(time.time()), scope=self.scope)
                    data['live'] = monitor.live
                    if route=='/api/logs':
                        ids = data.pop('clip_ids',[])
                        if can_listen and monitor.clips and ids:
                            data['recordings'] = monitor.clips.lookup(ids)
                    encoded = json.dumps(data, separators=(',',':'), allow_nan=False).encode()
                except (ValueError, OverflowError):
                    return self.reply(400,b'{}')
                except sqlite3.Error:
                    return self.reply(503,b'{}')
                except PermissionError:
                    return self.reply(403,b'{}')
                finally:
                    archive.readers.release()
                return self.reply(200, encoded)
            if not display and route=='/modulacao':
                self.record('Modulação','Página aberta')
                self.page(modulation_page)
            elif self.path == '/' or (not display and self.path in ('/analiticos','/logs')):
                self.record(AUDIT_ROUTES[route], 'Página aberta')
                self.page(readonly if self.viewer else panel)
            elif not display and self.path in ('/configuracoes','/atualizacoes'):
                self.record(AUDIT_ROUTES[route], 'Página aberta')
                self.page(admin)
            elif can_listen and not self.viewer and monitor.panels and self.path == '/settings/panels':
                self.reply(200,json.dumps(monitor.panels.public()).encode())
            elif sessions and not self.viewer and box and self.path == '/settings/hdmi':
                self.reply(200, json.dumps(appliance.hdmi_status(box.last_frame)).encode())
            elif sessions and not self.viewer and self.path == '/settings/storage':
                usage = appliance.card_usage(monitor.config.parent) if monitor.config else None
                self.reply(200, json.dumps(dict(storage=usage)).encode())
            elif not display and self.path == '/settings':
                state = monitor.state()
                data = dict(rows=state['rows'], ports=list(monitor.usb_devices().values()), gains=radio.GAINS, windows=radio.WINDOWS,
                            viewers=viewers.names() if viewers else None,
                            bots=monitor.bot.public() if monitor.bot else [])
                if can_listen and monitor.panels:
                    data['panels'] = monitor.panels.public()
                if viewers:
                    data['viewer_scopes'] = viewers.permissions()
                if can_listen and monitor.clips:
                    data['recordings'] = monitor.clips.rules
                    data['recording_warning'] = monitor.clips.warning
                data['bot'] = data['bots'][0] if data['bots'] else None
                self.reply(200, json.dumps(data).encode())
            elif not display and box and self.path == '/updates':
                self.reply(200,json.dumps(box.update_info()).encode())
            elif box and not display and self.path == '/thermal':
                self.reply(200, json.dumps(box.thermal.history, separators=(',', ':')).encode())
            elif self.path == '/state':
                data = monitor.state(display=display, web=not display, scope=self.scope)
                if not display:
                    data['read_only'] = bool(self.viewer)
                if can_listen:
                    data['can_listen'] = True
                if box:
                    if display and self.headers.get('X-FM-HDMI') == 'painted':
                        box.last_frame = time.monotonic()
                    data['box'] = box.info(display)
                data['indicator'] = appliance.panel_indicator(data)
                self.reply(200, json.dumps(data).encode())
            else:
                self.reply(404,b'{}')

        def device_poll(self):
            auth = self.headers.get('Authorization','')
            if not re.fullmatch('Bearer [a-f0-9]{64}',auth):
                return self.reply(401,b'{}')
            try:
                n = int(self.headers.get('Content-Length',0))
                if not 0<n<=512 or self.headers.get_content_type()!='application/json':
                    raise ValueError()
                payload = json.loads(self.rfile.read(n))
                result = monitor.panels.heartbeat(auth[7:],payload)
            except (ValueError,RecursionError,OverflowError):
                return self.reply(400,b'{}')
            except OSError:
                return self.reply(503,b'{}')
            self.reply(429 if result['status']=='busy' else 200,
                       json.dumps(result,separators=(',',':'),allow_nan=False).encode())

        def do_POST(self):
            if can_listen and monitor.panels and self.path=='/api/panel/v1':
                return self.device_poll()
            if display or self.headers.get('X-FM-Panel') != '1':
                return self.reply(403,b'{}')
            if sessions and self.path == '/login':
                return self.login()
            if not self.allowed():
                return
            if sessions and self.path == '/logout':
                sessions.logout(self.sid, self.client_address[0])
                return self.reply(200,b'{}',cookie=self.cookie(''))
            if sessions and self.path == '/session/activity':
                if not sessions.get(self.sid, renew=True):
                    return self.reply(401,b'{}')
                return self.reply(200,b'{}')
            if self.viewer:
                return self.reply(403,b'{}')
            if box and self.path.startswith('/update/'):
                try:
                    action = self.path[len('/update/'):]
                    if action == 'install':
                        n = int(self.headers.get('Content-Length',0))
                        if not 0 < n <= 128:
                            raise ValueError()
                        body = json.loads(self.rfile.read(n))
                        if not isinstance(body,dict):
                            raise ValueError()
                        box.request(action, body.get('version'))
                    else:
                        box.request(action)
                except ValueError:
                    return self.reply(400,b'{}')
                except OSError:
                    return self.reply(409,b'{}')
                self.record(AUDIT_ROUTES[self.path], 'Versão atual · '+appliance.VERSION, 'Solicitado')
                return self.reply(202,b'{}')
            if self.path == '/viewers' and not viewers:
                return self.reply(403,b'{}')
            if self.path == '/settings/hdmi' and (not box or not sessions):
                return self.reply(403,b'{}')
            if self.path not in ('/settings/modulation','/settings/panels','/settings/recordings','/settings/hdmi','/limits','/receivers','/telegram','/telegram/test','/viewers'):
                return self.reply(403,b'{}')
            try:
                n = int(self.headers.get('Content-Length',0))
                if not 0 < n <= 4096:
                    raise ValueError()
                data = json.loads(self.rfile.read(n))
                result = {}
                if self.path == '/settings/modulation':
                    detail = monitor.set_mod(data)
                    self.record('Modulação',detail)
                elif self.path == '/settings/panels':
                    if not (can_listen and monitor.panels):
                        return self.reply(403,b'{}')
                    detail = monitor.panels.change(data)
                    self.record('Painéis',detail)
                    result = monitor.panels.public()
                elif self.path == '/settings/recordings':
                    if not (can_listen and monitor.clips):
                        return self.reply(403,b'{}')
                    with monitor.lock:
                        monitor.clips.configure(data)
                    result['recordings'] = data
                    self.record('Gravações','\n'.join(
                        f"Canal {i} · "+('Ativo' if r['enabled'] else 'Inativo')+
                        f" · {r['before']}/{r['after']} s · {r['days']} dias · {r['mb']} MB · "+
                        ('Telegram ativo' if r['enabled'] and r['telegram'] else 'Telegram inativo')+
                        ' · '+', '.join(ALERT_TYPES[k] for k in r['types']) for i,r in enumerate(data,1)))
                elif self.path == '/settings/hdmi':
                    result = appliance.set_hdmi(data)
                    box.last_frame = None
                    detail = data['port']+' · '+data['mode'] if data['enabled'] else 'Desativar'
                    self.record('HDMI',detail,'Solicitado')
                elif self.path == '/viewers':
                    rows = monitor.rows
                    if isinstance(data,dict) and data.get('action')=='create' and 'scope' not in data:
                        # Compatibilidade com formulários anteriores. Nunca autorizar futuras sintonias.
                        data = dict(data,scope=station_keys(rows))
                    result['viewers'] = viewers.change(data,rows)
                    operation = {'create':'Conta criada','remove':'Conta excluída','reset':'Senha redefinida',
                                 'access':'Permissões alteradas'}
                    detail = ', '.join(f'0{n} {name} {mhz} MHz' for n,name,mhz in data.get('scope',()))
                    self.record('Usuários', (operation[data['action']]+' · '+data['name']+' '+detail).strip())
                    sessions.sweep()
                elif self.path in ('/limits','/receivers'):
                    notes = []
                    with monitor.lock:
                        before = monitor.rows
                        if self.path == '/limits':
                            monitor.save(data)
                        else:
                            if isinstance(data,dict):
                                if set(data)!={'rows','choices'} or not isinstance(data['choices'],dict):
                                    raise ValueError('Opções de troca inválidas.')
                                data,choices = data['rows'],data['choices']
                            else:
                                choices = {}
                            result['retuned'] = monitor.receivers(data,choices,notes)
                            if choices:
                                if monitor.panels:
                                    result['panels'] = monitor.panels.public()
                                result['bots'] = monitor.bot.public() if monitor.bot else []
                                result['rows'] = monitor.rows
                                if monitor.clips:
                                    result['recordings'] = monitor.clips.rules
                        after = monitor.rows
                    self.record(AUDIT_ROUTES[self.path], '\n'.join([changes_detail(before,after),*notes]))
                elif not monitor.bot or not password or not box:
                    return self.reply(403,b'{}')
                elif self.path == '/telegram':
                    result, detail = monitor.bot.configure(data)
                    self.record('Telegram', detail)
                else:
                    selected = monitor.bot.select(data)
                    if set(data)-{'bot_id'}:
                        raise ValueError()
                    result = selected.test()
                    for key,ok in result['tests'].items():
                        self.record('Teste do bot', f'Bot {selected.number} · '+TARGETS[key], 'Sucesso' if ok else 'Falha')
            except BotSelectionError as exc:
                return self.reply(400,json.dumps(dict(error=str(exc))).encode())
            except (ValueError, RecursionError) as exc:
                error = str(exc) if type(exc) == ValueError and not self.path.startswith('/telegram') else 'Dados inválidos.'
                if self.path.startswith('/telegram') and type(exc) == ValueError:
                    error = 'Verifique o token, o ID privado, o chat e o acesso ao Telegram.'
                return self.reply(400,json.dumps(dict(error=error)).encode())
            except (OSError,sqlite3.Error):
                return self.reply(500,b'{}')
            self.reply(200,json.dumps(result).encode())
    return Panel


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--presets', type=Path, default=ROOT/'local.json')
    parser.add_argument('--live', action='store_true')
    parser.add_argument('--telegram', action='store_true')
    parser.add_argument('--bind', default='127.0.0.1', type=ipaddress.IPv4Address)
    parser.add_argument('--port', type=int, default=8080)
    parser.add_argument('--cert', help='Certificado TLS em PEM')
    parser.add_argument('--key', help='Chave privada TLS em PEM')
    parser.add_argument('--ethernet', help='Modo dedicado, interface de rede cabeada')
    args = parser.parse_args()
    if args.ethernet and (not args.cert or len(os.getenv('FM_PASSWORD','')) < 12):
        parser.error('Modo dedicado requer TLS e senha com 12+ caracteres')
    if bool(args.cert) != bool(args.key):
        parser.error('Forneça --cert e --key juntos')
    password = os.getenv('FM_PASSWORD','')
    if args.bind.is_unspecified or (not args.bind.is_loopback and len(password)<12):
        parser.error('Informe o IPv4 da Ethernet e FM_PASSWORD com 12+ caracteres')
    os.umask(0o077)
    config = args.presets
    if not args.live and config == ROOT/'local.json':
        config = ROOT/'local-simulation.json'
    if not config.exists() and config in (ROOT/'local.json',ROOT/'local-simulation.json'):
        config.write_bytes((ROOT/'presets.json').read_bytes())
    rows = validate(json.loads(config.read_text(encoding='utf8')))
    if len(rows) != 4:
        parser.error('Use o arquivo de quatro canais do Sentinela Raspberry.')

    token, owner = os.getenv('FM_TOKEN',''), os.getenv('FM_OWNER','')
    if args.telegram and (not args.live or not token or not owner.isdecimal() or int(owner) <= 0):
        parser.error('Telegram exige --live, FM_TOKEN e FM_OWNER')
    box = appliance.Appliance(args.ethernet,args.port,config.parent) if args.ethernet else None
    bot = None
    if args.live and (box or args.telegram):
        bot = Bots(Path.home(), token if args.telegram else '', owner if args.telegram else '')
    archive = appliance.History(config.with_suffix('.history.sqlite' if args.live else '.demo.sqlite'),
                                box.thermal if box else None)
    threading.Thread(target=archive.watch, daemon=True).start()
    monitor = Monitor(rows, bot.emit if bot else print, args.live, config, archive)
    monitor.bot = bot
    if monitor.clips:
        threading.Thread(target=monitor.clips.run,daemon=True).start()
    endpoint = ('127.0.0.1',8091) if box else (str(args.bind),args.port)
    web = handler(monitor,password,box)
    panel = handler(monitor,'',box,display=True) if box else web
    with ThreadingHTTPServer(endpoint, panel) as server:
        if web.session_store:
            monitor.audit.maintain(startup=True)
            monitor.audit.record('(sistema)', '', 'Serviço', 'Sucesso', 'Inicialização · v'+appliance.VERSION)
            threading.Thread(target=web.session_store.watch, daemon=True).start()
        if args.cert:
            ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            ctx.load_cert_chain(args.cert, args.key)
            if box:
                threading.Thread(target=box.resources.watch, args=(archive,), daemon=True).start()
                threading.Thread(target=box.thermal.watch, daemon=True).start()
                threading.Thread(target=box.watch, args=(web,ctx), daemon=True).start()
            else:
                server.socket = ctx.wrap_socket(server.socket, server_side=True)
        if bot:
            bot.start(monitor)
        if monitor.panels and password:
            threading.Thread(target=monitor.panels.watch,daemon=True).start()
        for i in range(len(rows)):
            threading.Thread(target=worker,args=(monitor,i),daemon=True).start()
        print('RF' if args.live else 'SIMULAÇÃO', server.server_address, flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == '__main__':
    main()
