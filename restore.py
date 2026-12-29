"""Seleção local de versões do serviço dedicado. Executado apenas como monitor-rf."""
import contextlib
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import signal
import sqlite3
import stat
import sys
import tempfile
import threading
import time
from urllib.request import build_opener, ProxyHandler

# Ordem decrescente. Apenas pacotes revisados com o mesmo formato de dados.
# SHA-256 da concatenação dos oito digests binários na ordem abaixo.
FILES = 'VERSION admin.html appliance.py monitor.py painel.html presets.json radio.py usb_radio.py'.split()
COMPATIBLE = {
    '0.4.5': 'c55dbd24b9eca73b595cf9f645da8148b1e0fe43bc2af4b19652e71b70699dae',
    '0.4.4': '84373f30bc93cd696849aa2a330e1ff6998a9c5af60cad1ddfe3f12c2aec60e8',
    '0.4.3': '0ad6f79fd438cbf1813c1ba809d8bd5606e7e045d886a4a180092f98eec5ed6e',
}
DATABASES = ('local.history.sqlite', 'local.audit.sqlite')


def fingerprint(folder):
    h = hashlib.sha256()
    for name in FILES:
        path = folder/name
        info = path.lstat()
        if not stat.S_ISREG(info.st_mode) or not 0 < info.st_size <= 1024*1024:
            raise ValueError('Arquivo de versão inválido')
        h.update(hashlib.sha256(path.read_bytes()).digest())
    return h.hexdigest()


def catalog(releases, trusted_uid=0):
    """Nenhum caminho vem do navegador. A aplicação não pode alterar os pacotes."""
    found = {}
    allowed = list(COMPATIBLE)[:3]
    for folder in releases.glob('v*'):
        match = re.fullmatch(r'v([0-9]+\.[0-9]+\.[0-9]+)(?:-[a-f0-9]{16})?', folder.name)
        if not match or match[1] not in allowed or match[1] in found:
            continue
        try:
            if folder.is_symlink() or not folder.is_dir():
                continue
            for item in [releases, folder, *(folder/name for name in FILES)]:
                attrs = item.lstat()
                if attrs.st_uid != trusted_uid or attrs.st_mode & 0o022:
                    raise ValueError('Proprietário ou permissões inválidos')
            if (folder/'VERSION').read_text().strip() == match[1] and fingerprint(folder) == COMPATIBLE[match[1]]:
                found[match[1]] = folder
        except (OSError, ValueError):
            continue
    return {v:found[v] for v in allowed if v in found}


def safeguard(data):
    """Uma cópia de proteção por troca. Os bancos ativos nunca são substituídos."""
    files = [data/name for name in DATABASES if (data/name).is_file()]
    size = sum(p.stat().st_size + (Path(str(p)+'-wal').stat().st_size
               if Path(str(p)+'-wal').exists() else 0) for p in files)
    if shutil.disk_usage(data).free < size + 128*1024**2:
        raise ValueError('Espaço insuficiente para proteger os registros.')
    with tempfile.TemporaryDirectory(dir=data, prefix='.restore-') as tmp:
        for src in files:
            with contextlib.closing(sqlite3.connect(src.as_uri()+'?mode=ro',uri=True)) as db, \
                    contextlib.closing(sqlite3.connect(Path(tmp)/src.name)) as copy:
                deadline = time.monotonic()+120
                def progress(*_):
                    if time.monotonic() > deadline:
                        raise TimeoutError('Banco ocupado')
                db.backup(copy, pages=256, progress=progress)
                if copy.execute('PRAGMA quick_check').fetchall() != [('ok',)]:
                    raise ValueError('Falha ao conferir a cópia dos registros.')
        final = data/'restore-backup'
        final.mkdir(exist_ok=True, mode=0o700)
        for src in files:
            (Path(tmp)/src.name).replace(final/src.name)


def probe():
    with build_opener(ProxyHandler({})).open('http://127.0.0.1:8091/state', timeout=2) as r:
        state = json.load(r)
    return dict(version=state['box']['version'], ready=state['box']['ready'],
                channels=[i for i,c in enumerate(state['channels']) if c['m'] and not c['error']])


def restart_service():
    # A unidade instalada tem Restart=always. O systemd também encerra os filhos USB.
    os.kill(os.getpid(), signal.SIGTERM)


class Restore:
    def __init__(self, host, data, trusted_uid=0):
        self.host, self.data, self.uid = host, data, trusted_uid
        self.base = self.active = (host/'VERSION').read_text().strip()
        self.path = data/('restore-v'+self.base+'.json')
        self.lock = threading.Lock()
        self.busy = False
        self.choices = self.scan()
        self.note = ''
        self.history = []
        self.audit = self.archive = None

    def scan(self):
        try:
            return catalog(self.host.parent, self.uid)
        except OSError:
            return {}

    def save(self, phase, target, baseline=None):
        value = dict(phase=phase, target=target, baseline=baseline, history=self.history)
        tmp = self.path.with_suffix('.tmp')
        with tmp.open('w') as f:
            json.dump(value,f)
            f.flush()
            os.fsync(f.fileno())
        tmp.replace(self.path)

    def record(self, message, result):
        self.note = message
        self.history = [dict(ts=int(time.time()),version=self.active,message=message)]+self.history[:19]
        if self.audit:
            self.audit.record('(sistema)', '', 'Reversão', result, message)

    def boot(self):
        if not self.path.exists():
            return self.host
        try:
            state = json.loads(self.path.read_text())
            self.history = state['history'][:20]
            if not isinstance(self.history,list) or not all(isinstance(i,dict) and isinstance(i.get('ts'),int) for i in self.history):
                self.history = []
                raise ValueError()
            target = state['target']
            if state['phase'] not in ('pending','active') or target not in [self.base,*self.choices]:
                raise ValueError()
            if state['phase']=='active' and target == self.base:
                return self.host
            baseline = state['baseline'] if state['phase']=='pending' else None
            self.save('trial',target)
        except (KeyError, TypeError, ValueError, OSError):
            self.record('Restauração interrompida ou pacote inválido. Retorno à versão instalada.', 'Falha')
            with contextlib.suppress(OSError):
                self.save('active',self.base)
            return self.host
        self.active = target
        self.busy = True
        self.note = 'Verificando a versão e a recepção…'
        threading.Thread(target=self.verify,args=(baseline,),daemon=True).start()
        return self.host if target==self.base else self.choices[target]

    def verify(self, baseline):
        end = time.monotonic()+50
        while time.monotonic()<end:
            time.sleep(1)
            try:
                reading = probe()
                if reading['version']!=self.active:
                    continue
                if baseline and ((baseline['ready'] and not reading['ready'])
                                 or not set(baseline['channels']) <= set(reading['channels'])):
                    continue
            except (OSError, KeyError, ValueError, TypeError):
                continue
            self.record('Versão v'+self.active+' ativada e verificada.', 'Sucesso')
            try:
                self.save('active', self.active)
            except OSError:
                break
            self.busy = False
            return
        self.record('Falha no teste de saúde de v'+self.active+'. Retorno à versão instalada.', 'Falha')
        try:
            self.save('active',self.base)
        finally:
            restart_service()

    def info(self, box):
        data = box.update_info()
        if self.active != self.base:
            data['available'] = False
        data.update(base=self.base, versions=[v for v in self.choices if v!=self.active],
                    busy=self.busy or data.get('busy',False), restore_note=self.note)
        data['history'] = sorted(self.history+data.get('history',[]),
                                 key=lambda e:e['ts'],reverse=True)[:20]
        return data

    def request(self, box, body, record):
        with self.lock:
            if self.busy or box.update_info().get('busy'):
                raise FileExistsError()
            if not isinstance(body,dict) or set(body)!={'from','version'} or body.get('from')!=self.active:
                raise ValueError()
            target = body.get('version')
            if (not isinstance(target,str) or target==self.active or
                    (target!=self.base and (target not in self.choices or target not in self.scan()))):
                raise ValueError()
            dropped = self.audit.dropped if self.audit else 0
            record('Reversão',f'v{self.active} → v{target}', 'Solicitado')
            if self.audit and self.audit.dropped != dropped:
                self.note = 'Auditoria indisponível. Restauração cancelada.'
                raise OSError()
            self.busy = True
            self.note = 'Protegendo logs e auditoria antes da restauração…'
            threading.Thread(target=self.prepare,args=(target,),daemon=True).start()

    def flush(self):
        if self.archive:
            from appliance import HistoryCut
            barrier = HistoryCut()
            self.archive.queue.put_nowait(barrier)
            if not barrier.wait(10) or barrier.last_id is None:
                raise OSError('Gravação de eventos indisponível')

    def prepare(self, target):
        try:
            self.flush()
            if self.archive and not all((self.data/name).is_file() for name in DATABASES):
                raise OSError('Banco indisponível')
            safeguard(self.data)
            baseline = probe()
            if baseline['version'] != self.active:
                raise RuntimeError()
            time.sleep(1)
            self.flush()
            self.save('pending',target,baseline)
        except Exception as exc:
            detail = str(exc) if type(exc) is ValueError and str(exc).startswith('Espaço') else 'Confira os bancos e o serviço.'
            self.record('Restauração cancelada. '+detail, 'Falha')
            self.busy = False
            return
        restart_service()

    def wrap(self, original):
        # O monitor e os serviços são os da versão escolhida. Conservar apenas
        # o gerenciamento de versões atual, inclusive nas três aplicações anteriores.
        manager = self
        page = (self.host/'admin.html').read_bytes().partition(b'<template id="login">')[0]+b'</body></html>'
        if self.active!=self.base and self.active not in ('0.4.3','0.4.4','0.4.5'):
            page = page.replace('<a id="modLink" href="/modulacao">Modulação</a>'.encode(),b'')
        def handler(monitor, password, box=None, display=False):
            if not password or display or not box:
                return original(monitor,password,box,display)
            self.audit = monitor.audit
            if self.note.startswith('Restauração interrompida') and self.audit:
                self.audit.record('(sistema)', '', 'Reversão', 'Falha', self.note)
            self.archive = monitor.history
            base_handler = original(monitor,password,box,display)

            class Managed(base_handler):
                def page(self, body):
                    return super().page(page if self.path=='/atualizacoes' else body)

                def do_GET(self):
                    if self.path!='/updates':
                        return super().do_GET()
                    if not self.allowed():
                        return
                    if self.viewer:
                        return self.reply(403,b'{}')
                    self.reply(200,json.dumps(manager.info(box)).encode())

                def do_POST(self):
                    if self.path=='/update/rollback':
                        if self.headers.get('X-FM-Panel')!='1':
                            return self.reply(403,b'{}')
                        if not self.allowed():
                            return
                        if self.viewer:
                            return self.reply(403,b'{}')
                        try:
                            n = int(self.headers.get('Content-Length',0))
                            if not 0<n<=128:
                                raise ValueError()
                            manager.request(box,json.loads(self.rfile.read(n)),self.record)
                        except ValueError:
                            return self.reply(400,b'{}')
                        except OSError:
                            return self.reply(409,b'{}')
                        return self.reply(202,b'{}')
                    if manager.active!=manager.base and self.path=='/update/install':
                        return self.reply(409,json.dumps(dict(error='Volte à versão instalada antes de atualizar.')).encode())
                    if self.path.startswith('/update/'):
                        with manager.lock:
                            if manager.busy:
                                return self.reply(409,b'{}')
                            return super().do_POST()
                    return super().do_POST()
            return Managed
        return handler


def start_managed(host, data):
    manager = Restore(host,data)
    source = manager.boot()
    sys.path.insert(0,str(source))
    import monitor
    if monitor.ROOT != source or monitor.appliance.VERSION != manager.active:
        raise RuntimeError('Versão inconsistente')
    monitor.handler = manager.wrap(monitor.handler)
    monitor.main()
