"""Saída HDMI local e serviço da Ethernet, independentes da aquisição."""
import contextlib
import heapq
import zlib
import queue
from http.server import ThreadingHTTPServer
import ipaddress
import json
import os
from pathlib import Path
import re
import socket
import sqlite3
import subprocess
import threading
import time

VERSION = Path(__file__).with_name('VERSION').read_text().strip()
REQUESTS = Path('/run/monitor-rf')
STATUS = Path('/opt/monitor-rf/update.json')
ACTIONS = ('check', 'install', 'rollback')
CHECK_INTERVAL = 6 * 3600
CHECK_RETRY = 3600


def release_notice(status):
    # A consulta pode ter sido feita antes da instalação ou da reversão.
    tag = status.get('latest')
    if (status.get('available') is not True or not isinstance(tag,str)
            or not re.fullmatch(r'v(?:0|[1-9][0-9]{0,5})(?:[.](?:0|[1-9][0-9]{0,5})){2}',tag)):
        return None
    installed,sep,_ = VERSION.partition('-')
    target = tuple(map(int,tag[1:].split('.')))
    current = tuple(map(int,installed.split('.')))
    return tag if target > current or (target == current and sep) else None


def update_status():
    try:
        data = json.loads(STATUS.read_text())
        if isinstance(data,dict):
            return data
    except (OSError,ValueError):
        pass
    return {'message':'Nenhuma consulta realizada.'}


def sd_device(path, sysdev=Path('/sys/dev/block')):
    """Identifica o disco pelo dispositivo que contém o diretório de dados."""
    dev = path.stat().st_dev
    node = (sysdev / f'{os.major(dev)}:{os.minor(dev)}').resolve(strict=True)
    disk = node.parent if (node/'partition').exists() else node
    if not (re.fullmatch(r'(?:nvme\d+n\d+|sd[a-z]+)', disk.name)
            or (disk/'device/type').read_text().strip() == 'SD'):
        return None
    return disk, dev


def card_usage(path, boot=Path('/boot/firmware')):
    """Conta a partição de boot apenas se for outra partição do mesmo disco."""
    try:
        source = sd_device(path)
        if not source:
            return None
        disk, dev = source
        # O atributo size do Linux é expresso em setores de 512 bytes.
        capacity = int((disk/'size').read_text()) * 512
        paths = [path]
        try:
            other = sd_device(boot)
            if other and other[0] == disk and other[1] != dev:
                paths.append(boot)
        except (OSError, RuntimeError):
            pass
        total = used = available = 0
        for mount in paths:
            fs = os.statvfs(mount)
            total += fs.f_blocks * fs.f_frsize
            used += (fs.f_blocks - fs.f_bfree) * fs.f_frsize
            available += max(0, fs.f_bavail) * fs.f_frsize
        if not 0 <= used <= total <= capacity or not total:
            return None
        return dict(capacity=capacity, total=total, used=used, available=available,
                    boot=len(paths) == 2)
    except (OSError, ValueError, RuntimeError):
        return None


def panel_indicator(data):
    """Um único indicador para o navegador e o HDMI, independente dos alarmes de áudio."""
    if not data['live']:
        return dict(label='Simulação', level='warn')
    channels = [c for i,c in enumerate(data['channels'])
                if not data.get('rows') or data['rows'][i].get('enabled',True)]
    box = data.get('box')
    online = bool(box and box['ready'] and box['ip'])
    network = 'Ethernet OK' if online else 'Sem Ethernet'
    if not channels:
        rf, level = 'Sem canais', 'warn'
    elif any(c['error'] for c in channels):
        rf, level = 'RF indisponível', 'bad'
    elif any('rf' in c['active'] for c in channels):
        rf, level = 'RF em alerta', 'bad'
    elif any(not c['m'] for c in channels):
        rf, level = 'Aguardando RF', 'warn'
    elif any(c['below']['rf'] for c in channels):
        rf, level = 'RF baixa', 'warn'
    else:
        rf, level = 'RF OK', 'ok'
    if not box:
        return dict(label=rf, level=level)
    return dict(label=f'{network} - {rf}', level=level if online else 'bad')


def update_text(text):
    """Adapta mensagens de auxiliares antigos sem reescrever os registros locais."""
    if not text:
        return ''
    match = re.match(r'GitHub HTTP (\d{3})\b', text, re.I)
    if match:
        code = match[1]
        reason = ('Versão estável não encontrada ou indisponível.' if code == '404'
                  else 'Não foi possível acessar o serviço de atualizações.')
        return f'HTTP {code}. {reason} Tente novamente mais tarde.'
    text = re.sub(r'https?://[^\s/]*github(?:usercontent)?\.com\b\S*|cleziotc/sentinela-raspberry|github',
                  'serviço de atualizações', text, flags=re.I)
    return text.replace('Consultando as releases…', 'Consultando versões…').replace(
        'A release mudou.', 'A versão disponível mudou.')


def address(iface):
    if not re.fullmatch(r'[A-Za-z0-9_.-]{1,15}', iface):
        raise ValueError('Interface inválida')
    try:
        out = subprocess.check_output(['ip', '-j', '-4', 'addr', 'show', 'dev', iface],
                                      timeout=2, stderr=subprocess.DEVNULL)
        for dev in json.loads(out):
            if 'LOWER_UP' not in dev.get('flags', []):
                continue
            for addr in dev.get('addr_info', []):
                if addr.get('scope') == 'global':
                    return str(ipaddress.IPv4Address(addr['local']))
    except (OSError, subprocess.SubprocessError, KeyError, ValueError):
        pass
    return None


def _millidegrees(path):
    try:
        value = int(path.read_text().strip())
        if -50000 <= value <= 200000:
            return value
    except (OSError, ValueError):
        pass
    return None


def _zones(root):
    """Preserva o tipo do driver e associa cada limite à sua própria zona."""
    for zone in sorted(root.glob('thermal_zone[0-9]*')):
        try:
            kind = zone.joinpath('type').read_text().strip()
        except (OSError, ValueError):
            kind = ''
        label = next((name for name in ('CPU', 'DDR', 'GPU', 'SOC')
                      if name.lower() in kind.lower()), kind or zone.name)
        trips = {}
        for path in zone.glob('trip_point_*_type'):
            try:
                trip = path.read_text().strip()
            except (OSError, ValueError):
                continue
            level = _millidegrees(path.with_name(path.name[:-4]+'temp'))
            if trip in ('passive', 'hot', 'critical') and level and level > 0:
                trips[trip] = min(level, trips.get(trip, level))
        yield zone.name + '/' + kind, label, _millidegrees(zone/'temp'), trips


class Temperatures:
    """Uma coleta por equipamento, sem usar o lock dos canais nem depender da LAN."""
    def __init__(self, path, root=Path('/sys/class/thermal')):
        self.path, self.root = path, root
        self.buckets = {}
        self.pending = set()
        self.minute = None
        self.loaded = False
        self.summary = None
        self.history = {}
        self.updated = 0

    def persist(self, minute):
        # Relógio pode saltar após o primeiro NTP. Só publica a janela em uso.
        with sqlite3.connect(self.path, timeout=1) as db:
            db.execute('''CREATE TABLE IF NOT EXISTS thermal(
                minute INTEGER, sensor TEXT, low INTEGER, high INTEGER, peak INTEGER,
                PRIMARY KEY(minute, sensor))''')
            if not self.loaded:
                for m, key, low, high, peak in db.execute(
                        'SELECT * FROM thermal WHERE minute BETWEEN ? AND ?', (minute-1439, minute)):
                    self.merge((m, key), low, high, peak)
            db.execute('DELETE FROM thermal WHERE minute <= ?', (minute-DAYS*1440,))
            db.executemany('INSERT OR REPLACE INTO thermal VALUES(?,?,?,?,?)',
                           [(*k, *self.buckets[k]) for k in self.pending])
        self.loaded = True
        self.pending.clear()

    def merge(self, key, low, high, peak):
        old = self.buckets.get(key)
        if old:
            low = min(old[0], low)
            if old[1] >= high:
                high, peak = old[1:]
        self.buckets[key] = low, high, peak

    def sample(self, now):
        minute = now // 60
        changed = minute != self.minute
        zones = {key: (label, value, trips) for key, label, value, trips in _zones(self.root)}
        if changed:
            if self.minute is not None and abs(minute-self.minute) > 1:
                self.loaded = False
            self.buckets = {k:v for k,v in self.buckets.items() if minute-1440 < k[0] <= minute}
            self.pending.intersection_update(self.buckets)
        for key, (_, value, _) in zones.items():
            if value is not None:
                self.merge((minute, key), value, value, now)
                self.pending.add((minute, key))
        if changed or not self.loaded:
            try:
                self.persist(minute)
            except sqlite3.Error as exc:
                if changed:
                    print('Histórico térmico em memória:', type(exc).__name__, flush=True)
                self.loaded = False
        self.minute = minute
        sensors = []
        history = {}
        for key, (label, value, trips) in zones.items():
            rows = [[m*60, *v] for (m,k),v in self.buckets.items() if k == key]
            rows.sort()
            best = max(rows, key=lambda row: row[2], default=[None]*4)
            sensors.append(dict(id=key, label=label, current=value, trips=trips,
                                peak=best[2], at=best[3]))
            history[key] = rows
        # As referências publicadas são imutáveis até a próxima coleta.
        self.history = history
        self.summary = dict(ts=now, sensors=sensors, saved=self.loaded)
        self.updated = time.monotonic()

    def info(self):
        if time.monotonic()-self.updated > 30:
            return None
        return self.summary

    def watch(self):
        while True:
            try:
                self.sample(int(time.time()))
            except Exception as exc:
                self.summary = None
                print('Leitura térmica indisponível:', type(exc).__name__, flush=True)
            time.sleep(10)


def cpu_times(path=Path('/proc/stat')):
    """Contadores agregados de todos os núcleos. Guest já entra em user/nice."""
    try:
        with path.open(encoding='ascii') as stats:
            fields = stats.readline().split()
        if len(fields) < 9 or fields[0] != 'cpu':
            return None
        values = tuple(map(int, fields[1:9]))
        return values if min(values) >= 0 else None
    except (OSError, ValueError):
        return None


def cpu_percent(previous, current):
    if previous is None or current is None:
        return None
    delta = [b-a for a,b in zip(previous, current)]
    total = sum(delta)
    if total <= 0 or min(delta) < 0:
        return None
    # idle e iowait são intervalos sem execução na CPU.
    return round(100 * (total-delta[3]-delta[4]) / total, 1)


def ram_percent(path=Path('/proc/meminfo')):
    """A memória disponível inclui cache que o kernel pode liberar."""
    try:
        fields = {}
        with path.open(encoding='ascii') as mem:
            for line in mem:
                key, _, value = line.partition(':')
                if key in ('MemTotal', 'MemAvailable'):
                    fields[key] = int(value.split()[0])
                if len(fields)==2:
                    break
        total, available = fields['MemTotal'], fields['MemAvailable']
        if total > 0 and 0 <= available <= total:
            return round(100 * (total - available) / total, 1)
    except (OSError, ValueError, IndexError, KeyError):
        pass
    return None


class Resources:
    """Uma amostragem para todas as telas. Nenhuma escrita no cartão."""
    def __init__(self, path):
        self.path = path
        self.previous = None
        self.next_card = 0
        self.card = None
        self.latest = (0, None)

    def sample(self, now, archive=None):
        current = cpu_times()
        load = cpu_percent(self.previous, current)
        self.previous = current
        memory = ram_percent()
        card_sample = None
        if now >= self.next_card:
            card = card_usage(self.path)
            self.card = round(100 * card['used'] / card['total'], 1) if card else None
            card_sample = self.card
            self.next_card = now + 60
        self.latest = (now, dict(cpu_pct=load, ram_pct=memory, card_pct=self.card))
        if archive is not None:
            archive.append_system(load, memory, card_sample)

    def info(self):
        sampled, readings = self.latest
        return readings if time.monotonic()-sampled < 10 else None

    def watch(self, archive=None):
        while True:
            try:
                self.sample(time.monotonic(), archive)
            except Exception as exc:
                self.previous = None
                self.latest = (0, None)
                print('Indicadores indisponíveis:', type(exc).__name__, flush=True)
            time.sleep(2)


HDMI_SOCKET = Path('/run/sentinela-hdmi.sock')
HDMI_CONFIG = Path('/etc/monitor-rf-hdmi/output')


def hdmi_monitors(root):
    monitors = []
    for path in sorted(root.glob('card*-HDMI-A-*/status')):
        try:
            if path.read_text().strip() != 'connected':
                continue
        except OSError:
            continue
        folder = path.parent
        port = folder.name.partition('-')[2]
        label = ''
        try:
            modes = list(dict.fromkeys(m for m in (folder/'modes').read_text().splitlines()
                                       if re.fullmatch(r'[1-9][0-9]{2,4}x[1-9][0-9]{2,4}',m)))
        except OSError:
            modes = []
        try:
            block = (folder/'edid').read_bytes()[:128]
            for n in (54,72,90,108):
                if block[n:n+5]==b'\x00\x00\x00\xfc\x00':
                    label = ''.join(chr(c) for c in block[n+5:n+18] if 32<=c<=126).strip()
                    break
        except OSError:
            pass
        monitors.append(dict(port=port, path=folder.name, name=label, modes=modes))
    return monitors


def set_hdmi(data, root=Path('/sys/class/drm')):
    if (not isinstance(data,dict) or set(data)!={'enabled','port','mode'}
            or type(data['enabled']) is not bool or
            not all(isinstance(data[k],str) for k in ('port','mode'))):
        raise ValueError('Configuração HDMI inválida.')
    if data['enabled']:
        matches = [m for m in hdmi_monitors(root) if data['port']==m['port']]
        if len(matches)!=1 or data['mode'] not in ['auto',*matches[0]['modes']]:
            raise ValueError('Atualize os monitores e confira a saída e a resolução.')
    elif data['port'] or data['mode']:
        raise ValueError('Desativação HDMI inválida.')
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as client:
            client.settimeout(18)
            client.connect(str(HDMI_SOCKET))
            client.sendall(json.dumps(data).encode()+b'\n')
            with client.makefile('rb') as stream:
                result = json.loads(stream.readline(1024))
    except (OSError,ValueError) as exc:
        raise ValueError('Controle HDMI indisponível. Verifique a instalação do serviço local.') from exc
    if result.get('ok') is not True:
        raise ValueError(result.get('error','Falha no serviço HDMI.'))
    return result


def hdmi_status(last_frame, root=Path('/sys/class/drm')):
    monitors = hdmi_monitors(root)
    ports = [m['path'] for m in monitors]
    try:
        port,mode = HDMI_CONFIG.read_text().split()
    except (OSError,ValueError):
        port,mode = '','auto'
    unit = {}
    try:
        raw = subprocess.check_output(
            ['systemctl', 'show', 'monitor-rf-hdmi.service',
             '--property=ActiveState,SubState,UnitFileState,LoadState'],
            stderr=subprocess.DEVNULL, text=True, timeout=2)
        unit = dict(line.split('=',1) for line in raw.splitlines() if '=' in line)
    except (OSError, subprocess.SubprocessError):
        pass
    return dict(ports=ports, monitors=monitors, port=port, mode=mode,
                control=HDMI_SOCKET.is_socket(), active=unit.get('ActiveState'), sub=unit.get('SubState'),
                startup=unit.get('UnitFileState'), loaded=unit.get('LoadState'),
                desktop=Path('/etc/systemd/system/display-manager.service').exists(),
                rendering=last_frame is not None and time.monotonic()-last_frame < 8)


class Appliance:
    def __init__(self, iface, port, data_dir=None):
        self.iface, self.port = iface, port
        self.ip = None
        self.resources = Resources(data_dir or Path.home())
        self.last_frame = None
        self.thermal = Temperatures(Path.home() / "thermal.sqlite")
        self.update_lock = threading.Lock()
        self.update_tag = None
        self.next_check = time.monotonic()+60
        self.ready = False

    def info(self, display):
        state = dict(version=VERSION, ip=self.ip, port=self.port, ready=self.ready,
                     interface=self.iface, display=display, thermal=self.thermal.info(),
                     resources=self.resources.info(), update_tag=self.update_tag)
        return state

    def update_info(self):
        data = update_status()
        data.pop('access', None)
        for key in ('message', 'notes'):
            if key in data:
                data[key] = update_text(data[key])
        for item in data.get('history', []):
            item['message'] = update_text(item.get('message'))
        try:
            previous = (STATUS.parent/'previous/VERSION').read_text().strip()
        except OSError:
            previous = None
        pending = any((REQUESTS/k).exists() for k in ACTIONS)
        return dict(data, version=VERSION, previous=previous, busy=pending or data.get('busy',False))

    def request(self, action, expected=None):
        if action not in ACTIONS:
            raise ValueError('Ação inválida')
        with self.update_lock:
            if any((REQUESTS/k).exists() for k in ACTIONS):
                raise FileExistsError()
            # Se a consulta mudou desde a confirmação, pedir uma nova revisão.
            if action=='install' and (not expected or expected!=release_notice(update_status())):
                raise FileExistsError()
            (REQUESTS/action).touch(mode=0o600, exist_ok=False)

    def poll_release(self):
        # Apenas o serviço de atualização consulta a rede. As telas leem o cache.
        data = update_status()
        now, tick = time.time(), time.monotonic()
        if data.get('busy'):
            # O serviço de atualização tem limite de cinco minutos.
            try:
                if now-STATUS.stat().st_mtime < 300:
                    return
            except OSError:
                return
        else:
            self.update_tag = release_notice(data)
        if not self.ready or tick < self.next_check:
            return
        checked = data.get('checked')
        if (data.get('latest') and isinstance(checked,(int,float))
                and 0 <= now-checked < CHECK_INTERVAL):
            return
        try:
            self.request('check')
        except FileExistsError:
            return
        except OSError as exc:
            print('Verificação automática indisponível',type(exc).__name__,flush=True)
        self.next_check = tick+CHECK_RETRY

    def watch(self, panel, context):
        server = None
        while True:
            ip = address(self.iface)
            if ip != self.ip or (ip and not self.ready):
                self.ready = False
                if server:
                    server.shutdown()
                    server.server_close()
                    server = None
                self.ip = ip
                if ip:
                    try:
                        server = ThreadingHTTPServer((ip, self.port), panel)
                        server.socket = context.wrap_socket(server.socket, server_side=True,
                                                            do_handshake_on_connect=False)
                        threading.Thread(target=server.serve_forever, daemon=True).start()
                        self.ready = True
                    except OSError as exc:
                        print('Painel Ethernet indisponível', type(exc).__name__, flush=True)
            self.poll_release()
            time.sleep(3)


# A aquisição apenas enfileira dados. Um gravador separado agrupa os blocos
# recebidos e faz uma transação por lote, inclusive sem clientes conectados.
DAYS = 90
DIAGNOSTICS = ('ppm','floor')
SYSTEM_METRICS = ('cpu', 'ram', 'card')
METRICS = ('rf', 'audio', 'pilot', 'rds', 'rds_raw', 'rds_floor', 'clip')
CLASSES = ('alert', 'fault', 'recovery', 'ended')
PERIODS = (1, 6, 24, 168, 720, 2160)


def escalation(metric, before, after):
    return metric=='audio' and 'Áudio baixo' in before and 'silêncio em L+R' in after


class HistoryCut(threading.Event):
    """Último evento gravado antes da consulta às ocorrências ativas."""
    last_id = None


class History:
    def __init__(self, path, thermal=None):
        self.path = path
        self.thermal = thermal
        self.queue = queue.Queue(maxsize=8192)
        self.dropped = 0
        self.error = None
        self.pending = {}
        self.events = []
        # Trechos observados por execução. O início nunca é herdado de outro boot.
        self.current = {}
        self.spans = {}
        self.last_write = self.last_prune = 0
        self.first_data = False
        self.initialized = False
        self.readers = threading.BoundedSemaphore(2)

    def append(self, channel, preset, values=None, event=None, timestamp=None):
        try:
            epoch = time.time() if timestamp is None else timestamp
            self.queue.put_nowait((epoch, channel, preset['name'],
                                   preset['mhz'], values, event))
        except queue.Full:
            self.dropped += 1

    def append_system(self, cpu, ram, card):
        # O slot zero é reservado ao equipamento, sem depender de uma emissora.
        try:
            self.queue.put_nowait((int(time.time()), 0, None, None, (cpu,ram,card), None))
        except queue.Full:
            self.dropped += 1

    def collect(self, record):
        ts, slot, name, mhz, values, event = record
        if event:
            self.events.append((int(ts), slot, name, mhz, *event))
            return
        if slot:
            # As leituras chegam a cada 250 ms. Em falha USB há tentativas
            # a cada 3 s. Não atravessar lacunas longas ou uma troca de sintonia.
            ident = (slot,name,mhz)
            last = self.current.get(slot)
            finish = int(ts)
            if last and last[0]==ident and 0 <= ts-last[2] <= 5:
                begin = last[1]
            elif values == ():
                self.current.pop(slot,None)
                return
            else:
                begin = int(ts - (0.25 if values else 0))
            self.spans[ident,begin] = finish
            if values == ():
                self.current.pop(slot,None)
                return
            self.current[slot] = (ident,begin,ts)
            if values is None:
                return
        key = (int(ts)//60, slot, name, mhz)
        if key not in self.pending:
            fields = METRICS+DIAGNOSTICS if slot else SYSTEM_METRICS
            self.pending[key] = [[None, None, 0., 0] for _ in fields]
        for stat, value in zip(self.pending[key], values):
            if value is not None:
                stat[0] = min(stat[0], value) if stat[3] else value
                stat[1] = max(stat[1], value) if stat[3] else value
                stat[2] += value
                stat[3] += 1

    @staticmethod
    def upgrade_events(db):
        # Os registros da 0.4.0/1 não continham duração. Procure o disparo na
        # base integral, antes de aplicar filtros, paginação ou recorte de 24 h.
        fields = {r[1] for r in db.execute('PRAGMA table_info(events)')}
        if 'evidence' not in fields:
            db.execute('ALTER TABLE events ADD COLUMN evidence BLOB')
        if 'duration' not in fields:
            db.execute('ALTER TABLE events ADD COLUMN duration INTEGER')
        if 'clip_ref' not in fields:
            # Identificar cada arquivo pela emissora do evento, inclusive na v0.2.1.
            db.execute('BEGIN IMMEDIATE')
            db.execute('ALTER TABLE events ADD COLUMN clip_ref TEXT')
            for ident,blob in db.execute('SELECT id,evidence FROM events WHERE evidence IS NOT NULL'):
                with contextlib.suppress(ValueError,AttributeError,zlib.error):
                    ref = json.loads(zlib.decompress(blob)).get('clip_id')
                    if isinstance(ref,str):
                        db.execute('UPDATE events SET clip_ref=? WHERE id=?',(ref,ident))
        db.execute('CREATE INDEX IF NOT EXISTS event_clip ON events(clip_ref) WHERE clip_ref IS NOT NULL')
        if not db.execute("SELECT 1 FROM events WHERE kind='recovery' AND duration IS NULL LIMIT 1").fetchone():
            return
        started = {}
        for ident, ts, station, metric, kind, detail, seconds in db.execute(
                'SELECT id,ts,station,metric,kind,detail,duration FROM events ORDER BY id'):
            key = station, metric
            if kind in ('recovery','ended'):
                start,_ = started.pop(key, (None,None))
                if seconds is None:
                    # -1 sinaliza um par incompleto, inclusive após a retenção.
                    elapsed = ts-start if start is not None and ts >= start else -1
                    db.execute('UPDATE events SET duration=? WHERE id=?', (elapsed,ident))
            else:
                prior, label = started.get(key, (ts,''))
                started[key] = (prior if escalation(metric,label,detail) else ts, detail)

    def flush(self, now):
        columns, merge = [], []
        for k in METRICS:
            columns.extend([k+'_lo REAL', k+'_hi REAL', k+'_total REAL', k+'_n INTEGER'])
            for suffix, op in (('_lo','min'), ('_hi','max')):
                col = k + suffix
                merge.append(f'{col}=coalesce({op}({col},excluded.{col}),{col},excluded.{col})')
            for suffix in ('_total','_n'):
                col = k + suffix
                merge.append(f'{col}={col}+excluded.{col}')
        prune = not self.initialized or now//60 != self.last_prune
        with contextlib.closing(sqlite3.connect(self.path, timeout=2)) as db, db:
            if not self.initialized:
                db.execute('PRAGMA journal_mode=WAL')
                db.executescript('''
                    CREATE TABLE IF NOT EXISTS diagnostic_readings(
                        station INTEGER,minute INTEGER,metric TEXT,low REAL,high REAL,total REAL,n INTEGER,
                        PRIMARY KEY(station,minute,metric)) WITHOUT ROWID;
                    CREATE INDEX IF NOT EXISTS by_diagnostic_minute ON diagnostic_readings(minute);
                    CREATE TABLE IF NOT EXISTS system_readings(
                        minute INTEGER, metric TEXT, low REAL, high REAL, total REAL, n INTEGER,
                        PRIMARY KEY(minute,metric)) WITHOUT ROWID;
                    CREATE TABLE IF NOT EXISTS stations(
                        id INTEGER PRIMARY KEY, slot INTEGER, name TEXT, mhz REAL,
                        UNIQUE(slot,name,mhz));
                    CREATE TABLE IF NOT EXISTS coverage(
                        station INTEGER, first INTEGER, last INTEGER,
                        PRIMARY KEY(station,first)) WITHOUT ROWID;
                    CREATE INDEX IF NOT EXISTS by_last ON coverage(last);
                    CREATE TABLE IF NOT EXISTS events(
                        id INTEGER PRIMARY KEY, ts INTEGER, station INTEGER,
                        metric TEXT, kind TEXT, detail TEXT);
                    CREATE INDEX IF NOT EXISTS by_time ON events(ts);
                    CREATE INDEX IF NOT EXISTS by_station ON events(station,ts);
                    CREATE TABLE IF NOT EXISTS readings(
                        minute INTEGER, station INTEGER, '''+','.join(columns)+''',
                        PRIMARY KEY(station,minute)) WITHOUT ROWID;
                    CREATE INDEX IF NOT EXISTS by_minute ON readings(minute);
                ''')
                self.upgrade_events(db)
            ids = {}
            def station(slot, name, mhz):
                key = (slot, name, mhz)
                if key not in ids:
                    db.execute('INSERT OR IGNORE INTO stations(slot,name,mhz) VALUES(?,?,?)', key)
                    ids[key] = db.execute('SELECT id FROM stations WHERE slot=? AND name=? AND mhz=?',key).fetchone()[0]
                return ids[key]
            sql = ('INSERT INTO readings VALUES('+','.join('?' for _ in range(2+len(columns)))+
                   ') ON CONFLICT(station,minute) DO UPDATE SET '+','.join(merge))
            for (minute,slot,name,mhz),stats in self.pending.items():
                if slot == 0:
                    db.executemany('''INSERT INTO system_readings VALUES(?,?,?,?,?,?)
                        ON CONFLICT(minute,metric) DO UPDATE SET low=min(low,excluded.low),
                        high=max(high,excluded.high),total=total+excluded.total,n=n+excluded.n''',
                        [(minute,k,*stat) for k,stat in zip(SYSTEM_METRICS,stats) if stat[3]])
                else:
                    sid = station(slot,name,mhz)
                    db.execute(sql,(minute,sid,*(v for stat in stats[:len(METRICS)] for v in stat)))
                    # Tabela separada preserva o formato usado pelas versões anteriores.
                    db.executemany('''INSERT INTO diagnostic_readings VALUES(?,?,?,?,?,?,?)
                        ON CONFLICT(station,minute,metric) DO UPDATE SET low=min(low,excluded.low),
                        high=max(high,excluded.high),total=total+excluded.total,n=n+excluded.n''',
                        [(sid,minute,k,*stat) for k,stat in zip(DIAGNOSTICS,stats[len(METRICS):]) if stat[3]])
            for (identity,first),last in self.spans.items():
                db.execute('''INSERT INTO coverage VALUES(?,?,?) ON CONFLICT(station,first)
                              DO UPDATE SET last=max(last,excluded.last)''',
                           (station(*identity),first,last))
            for ts,slot,name,mhz,metric,kind,detail,*extra in self.events:
                # Compactar na thread de histórico, fora da aquisição de RF.
                evidence = None
                if len(extra)>1 and extra[1]:
                    evidence = zlib.compress(json.dumps(extra[1],separators=(',',':')).encode(),3)
                clip = extra[1].get('clip_id') if evidence else None
                db.execute('INSERT INTO events(ts,station,metric,kind,detail,duration,evidence,clip_ref) VALUES(?,?,?,?,?,?,?,?)',
                           (ts,station(slot,name,mhz),metric,kind,detail,extra[0] if extra else None,evidence,clip))
            if prune:
                db.execute('DELETE FROM system_readings WHERE minute<=?',(now//60-DAYS*1440,))
                db.execute('DELETE FROM readings WHERE minute<=?',(now//60-DAYS*1440,))
                db.execute('DELETE FROM diagnostic_readings WHERE minute<=?',(now//60-DAYS*1440,))
                db.execute('DELETE FROM events WHERE ts<=?',(now-DAYS*86400,))
                db.execute('DELETE FROM coverage WHERE last<=?',(now-DAYS*86400,))
                db.execute('''DELETE FROM stations WHERE NOT EXISTS
                    (SELECT 1 FROM readings WHERE station=stations.id) AND NOT EXISTS
                    (SELECT 1 FROM events WHERE station=stations.id) AND NOT EXISTS
                    (SELECT 1 FROM coverage WHERE station=stations.id)''')
            last_id = db.execute('SELECT coalesce(max(id),0) FROM events').fetchone()[0]
        self.last_id = last_id
        self.first_data = self.first_data or bool(self.pending)
        self.pending.clear()
        self.events.clear()
        self.spans.clear()
        self.initialized = True
        self.last_prune, self.last_write = now//60, time.monotonic()
        self.error = None

    def watch(self):
        while True:
            try:
                item = self.queue.get(timeout=1)
                if isinstance(item, HistoryCut):
                    try:
                        if self.spans or self.pending or self.events or not self.initialized:
                            self.flush(int(time.time()))
                        if not self.error:
                            item.last_id = self.last_id
                    except (OSError,sqlite3.Error):
                        self.error = 'Gravação indisponível.'
                    finally:
                        item.set()
                    continue
                self.collect(item)
            except queue.Empty:
                pass
            now = int(time.time())
            if (self.initialized and not self.events and (self.first_data or not self.pending)
                    and self.last_prune == now//60
                    and time.monotonic()-self.last_write < 30):
                continue
            try:
                self.flush(now)
            except (sqlite3.Error, OSError) as exc:
                if not self.error:
                    print('Arquivo histórico indisponível:', type(exc).__name__, flush=True)
                self.error = 'Gravação indisponível. Verifique o disco e o espaço livre.'
                # Limita o uso de RAM se o disco permanecer inacessível.
                if len(self.pending) > 512 or len(self.events) > 4096 or len(self.spans)>512:
                    self.dropped += len(self.pending)+len(self.events)+len(self.spans)
                    self.events.clear()
                    self.spans.clear()
                    self.pending.clear()
                time.sleep(3)

    def day(self, now, last_id, ongoing, selected=None, coverage=None, incomplete=None):
        """Lê até o marcador, sem repetir uma falha que fechou durante a consulta."""
        closed, pending = [], {}
        partial = False
        with contextlib.closing(sqlite3.connect(self.path, timeout=2)) as db:
            if coverage is not None:
                # Antes da v0.1.7 há níveis agregados, mas nenhum intervalo exato.
                for slot,name,mhz in db.execute('''SELECT DISTINCT slot,name,mhz
                        FROM readings JOIN stations ON readings.station=stations.id
                        WHERE minute>? AND minute<=?''',(now//60-1440,now//60)):
                    if selected is None or slot in selected:
                        coverage.setdefault((slot,name,mhz),[])
                for slot,name,mhz,first,last in db.execute('''
                        SELECT slot,name,mhz,first,last FROM coverage
                        JOIN stations ON coverage.station=stations.id
                        WHERE last>? AND first<=? ORDER BY first''',(now-86400,now)):
                    if selected is None or slot in selected:
                        coverage.setdefault((slot,name,mhz),[]).append((max(first,now-86400),min(last,now)))
            for slot,name,mhz,metric,ts,seconds,kind,detail in db.execute("""
                    SELECT slot,name,mhz,metric,ts,duration,kind,detail
                    FROM events JOIN stations ON events.station=stations.id
                    WHERE ts>? AND ts<=? AND events.id<=? ORDER BY ts,events.id""",
                    (now-86400,now,last_id)):
                if selected is not None and slot not in selected:
                    continue
                identity = (slot,name,mhz,metric)
                if kind in ('recovery','ended'):
                    closed.append((*identity,ts,seconds) + (('ended',) if kind=='ended' else ()))
                    pending.pop(identity,None)
                else:
                    if identity in pending and metric!='sdr' and not escalation(metric,pending[identity],detail):
                        partial = True
                        if incomplete is not None:
                            incomplete.add(identity[:3])
                    pending[identity] = detail
        missing = pending.keys()-{r[:4] for r in ongoing}
        if incomplete is not None:
            incomplete.update(identity[:3] for identity in missing)
        return closed, partial or bool(missing)

    @staticmethod
    def failure_time(db, station, metric, start, now, ongoing):
        """Une intervalos por fim decrescente, sem carregar 90 dias na RAM."""
        sid,slot,name,mhz = station
        active = {key:(end,max(start,end-seconds))
                  for ch,label,freq,key,end,seconds in ongoing
                  if (ch,label,freq)==(slot,name,mhz) and (not metric or key==metric)
                  and start<end<=now}
        sql = """SELECT ts,metric,kind,duration,detail FROM events
                 WHERE station=? AND ts>? AND ts<=?"""
        args = [sid,start,now]
        if metric:
            sql += ' AND metric=?'
            args.append(metric)
        partial = False

        def closed():
            nonlocal partial
            # Um texto de falha pode mudar sem abrir uma nova ocorrência.
            following = {key:None for key in active}
            for end,key,kind,seconds,detail in db.execute(sql+' ORDER BY ts DESC,id DESC',args):
                if kind in ('recovery','ended'):
                    following[key] = None
                    if seconds is None or seconds < 0:
                        partial = True
                    else:
                        yield end,max(start,end-seconds)
                else:
                    if key not in following or (following[key] is not None and key!='sdr'
                                                and not escalation(key,detail,following[key])):
                        partial = True
                    following[key] = detail

        # Cada intervalo só acrescenta a parte anterior ao trecho já contado.
        total, edge = 0, now
        live = sorted(active.values(),reverse=True)
        for end,begin in heapq.merge(closed(),live,reverse=True):
            total += max(0,min(end,edge)-begin)
            edge = min(edge,begin)
        return dict(seconds=total, partial=partial, active=bool(active))

    def allows_clip(self, ref, scope):
        with contextlib.closing(sqlite3.connect(self.path,timeout=2)) as db:
            record = db.execute('''SELECT slot,name,mhz FROM events JOIN stations ON station=stations.id
                                   WHERE clip_ref=? LIMIT 1''',(ref,)).fetchone()
        return record is not None and list(record) in scope

    def read(self, route, params, now, ongoing=(), report=None, scope=None):
        hours = int(params.get('hours','24'))
        sid = int(params.get('station','0'))
        if hours not in PERIODS or not 0 <= sid <= 2**53:
            raise ValueError()
        end = now//60
        start = end-hours*60+1
        step = {1:1,6:1,24:1,168:10,720:30,2160:90}[hours]
        data = dict(start=start*60, end=end*60, step=step, error=self.error, dropped=self.dropped)
        with contextlib.closing(sqlite3.connect(self.path,timeout=2)) as db:
            db.execute('BEGIN')  # Mesma leitura para séries, diagnósticos, contagem e página.
            stations = db.execute('SELECT id,slot,name,mhz FROM stations ORDER BY slot,id DESC').fetchall()
            if scope is not None:
                stations = [r for r in stations if list(r[1:]) in scope]
                if sid and not any(r[0]==sid for r in stations):
                    raise PermissionError()
            data['stations'] = stations
            if route=='/api/series' and params.get('summary')=='1':
                # Consulta pequena sob demanda, sempre limitada às identidades visíveis.
                slot = int(params.get('slot','0'))
                ref = next((r for r in stations if r[1]==slot and r[2]==params.get('name')
                            and r[3]==float(params.get('mhz','0'))),None)
                if not ref:
                    return dict(range=[None,None])
                extrema = db.execute('''SELECT min(low),max(high) FROM diagnostic_readings
                        WHERE station=? AND metric='ppm' AND minute BETWEEN ? AND ?''',
                        (ref[0],end-1439,end)).fetchone()
                return dict(range=extrema)
            if route == '/api/logs':
                where, args = ['ts>?','ts<=?'], [now-hours*3600,now]
                if scope is not None:
                    where.append('station IN ('+(','.join('?' for _ in stations) or 'NULL')+')')
                    args.extend(r[0] for r in stations)
                if sid:
                    where.append('station=?')
                    args.append(sid)
                for name, choices in [('metric',METRICS[:4]+('sdr',)),('kind',CLASSES)]:
                    val = params.get(name)
                    if val:
                        if val not in choices:
                            raise ValueError()
                        where.append(name+'=?')
                        args.append(val)
                page = int(params.get('page','0'))
                if not 0 <= page <= 1000000:
                    raise ValueError()
                order = 'ASC' if params.get('order')=='asc' else 'DESC'
                sql = ' FROM events WHERE '+' AND '.join(where)
                # Classificação filtra linhas, não a duração dos pares de eventos.
                station = next((r for r in stations if r[0]==sid),None) if sid else None
                if station:
                    total = self.failure_time(db,station,params.get('metric'),now-hours*3600,now,ongoing)
                    if self.dropped or self.error:
                        total['partial'] = True
                    data['failure_time'] = total
                    if report:
                        data['times'] = {k:self.failure_time(db,station,k,now-hours*3600,now,ongoing)
                                         for k in METRICS[:4]+('sdr',) if not params.get('metric') or k==params['metric']}
                data['count'] = db.execute('SELECT count(*)'+sql,args).fetchone()[0]
                if report:
                    # Mesmo recorte e mesma transação da tela, sem paginação em memória.
                    return report(db,data,sql,args,order)
                entries = db.execute('SELECT ts,station,metric,kind,detail,duration,clip_ref'+sql+
                    f' ORDER BY ts {order},id {order} LIMIT 50 OFFSET ?',args+[page*50]).fetchall()
                data['rows'] = [row[:-1] for row in entries]
                ids = [row[-1] for row in entries]
                if any(ids):
                    data['clip_ids'] = ids
                return data

            if not sid and stations:
                sid = stations[0][0]
            data['station'] = sid
            # Até 1440 intervalos. Média ponderada pela quantidade de blocos válidos.
            fields = ','.join(f'min({k}_lo),round(sum({k}_total)/sum({k}_n),4),max({k}_hi)' for k in METRICS)
            data['rows'] = db.execute(f'''SELECT (minute-?)/? AS bucket,{fields}
                FROM readings WHERE station=? AND minute BETWEEN ? AND ?
                GROUP BY bucket ORDER BY bucket''',(start,step,sid,start,end)).fetchall()
            data['diagnostics'] = db.execute('''SELECT metric,(minute-?)/? AS bucket,
                    min(low),round(sum(total)/sum(n),4),max(high)
                    FROM diagnostic_readings WHERE station=? AND minute BETWEEN ? AND ?
                    GROUP BY metric,bucket ORDER BY metric,bucket''',(start,step,sid,start,end)).fetchall()
            data['system'] = db.execute('''SELECT metric,(minute-?)/? AS bucket,
                    min(low),round(sum(total)/sum(n),2),max(high)
                    FROM system_readings WHERE minute BETWEEN ? AND ?
                    GROUP BY metric,bucket ORDER BY metric,bucket''',(start,step,start,end)).fetchall()
        data['heat'] = []
        data['heatError'] = bool(self.thermal and self.thermal.summary and not self.thermal.loaded)
        if self.thermal and self.thermal.path.exists():
            with contextlib.closing(sqlite3.connect(self.thermal.path,timeout=2)) as db:
                # Para empates, prefira o primeiro pico. O fator separa miligraus e Unix em segundos.
                data['heat'] = db.execute('''SELECT sensor,(minute-?)/? AS bucket,min(low),max(high),
                    -max(high * 10000000000 - peak) + max(high) * 10000000000
                    FROM thermal WHERE minute BETWEEN ? AND ? GROUP BY sensor,bucket ORDER BY sensor,bucket''',
                    (start,step,start,end)).fetchall()
        return data


class Audit:
    """Diário local do painel, independente do histórico de medições."""
    def __init__(self, path):
        self.path = path
        self.dropped = 0
        self.lock = threading.Lock()
        self.next_cleanup = 0

    @contextlib.contextmanager
    def connection(self):
        with contextlib.closing(sqlite3.connect(self.path, timeout=1)) as db, db:
            db.row_factory = sqlite3.Row
            db.execute("""CREATE TABLE IF NOT EXISTS audit(
                id INTEGER PRIMARY KEY, ts INTEGER NOT NULL, actor TEXT NOT NULL,
                ip TEXT NOT NULL, action TEXT NOT NULL, result TEXT NOT NULL,
                detail TEXT NOT NULL, ref TEXT NOT NULL)""")
            db.execute("CREATE INDEX IF NOT EXISTS audit_time ON audit(ts,id)")
            db.execute("CREATE INDEX IF NOT EXISTS audit_actor ON audit(actor,ts)")
            db.execute("CREATE INDEX IF NOT EXISTS audit_session ON audit(ref,action)")
            yield db

    def record(self, actor, ip, action, result, detail, ref='', ts=None):
        # Apenas campos selecionados pelo servidor. A referência não autentica a sessão.
        now = int(time.time())
        with self.lock:
            try:
                with self.connection() as db:
                    db.execute("""INSERT INTO audit(ts,actor,ip,action,result,detail,ref)
                                  VALUES(?,?,?,?,?,?,?)""",
                               (now if ts is None else int(ts), actor, ip, action, result, detail, ref))
            except sqlite3.Error:
                self.dropped += 1
                print('Falha ao registrar auditoria do painel.', flush=True)

    def maintain(self, startup=False):
        now = int(time.time())
        if not startup and now < self.next_cleanup:
            return
        with self.lock:
            try:
                with self.connection() as db:
                    db.execute('DELETE FROM audit WHERE ts<=?', (now-DAYS*86400,))
                    if startup:
                        # Sessões ficam na memória. Não atribuir um logout ao operador.
                        db.execute("""INSERT INTO audit(ts,actor,ip,action,result,detail,ref)
                            SELECT ?,a.actor,a.ip,'Encerramento','Sucesso',
                            'Sessão anterior encerrada por reinício. Horário da detecção.',a.ref
                            FROM audit a WHERE a.action='Login' AND a.result='Sucesso'
                            AND NOT EXISTS (SELECT 1 FROM audit b WHERE b.ref=a.ref
                            AND b.action IN ('Logout','Expiração','Encerramento'))""", (now,))
                self.next_cleanup = now + 60
            except sqlite3.Error:
                print('Falha na manutenção da auditoria.', flush=True)

    def read(self, params, now, report=None):
        hours = int(params.get('hours', 24))
        page = int(params.get('page', 0))
        order = params.get('order', 'desc')
        if hours not in PERIODS or not 0 <= page <= 10**8 or order not in ('asc','desc'):
            raise ValueError()
        where, args = 'ts>? AND ts<=?', [now-hours*3600, now]
        for key in ('actor','action','result'):
            if params.get(key):
                where += ' AND '+key+'=?'
                args.append(params[key])
        with self.connection() as db:
            db.execute('BEGIN')
            actors = [r[0] for r in db.execute(
                'SELECT DISTINCT actor FROM audit WHERE ts>? ORDER BY actor COLLATE NOCASE',
                (now-DAYS*86400,))]
            count = db.execute('SELECT COUNT(*) FROM audit WHERE '+where, args).fetchone()[0]
            if report:
                return report(db,dict(count=count,dropped=self.dropped),' FROM audit WHERE '+where,args,order)
            rows = [dict(r) for r in db.execute(
                'SELECT ts,actor,ip,action,result,detail,ref FROM audit WHERE '+where+
                f' ORDER BY ts {order},id {order} LIMIT 50 OFFSET ?', args+[page*50])]
        return dict(actors=actors, count=count, rows=rows, dropped=self.dropped)
