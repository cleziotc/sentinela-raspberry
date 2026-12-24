"""Atualização local do Monitor RF. Nenhum programa do pacote é executado como root."""
import fcntl
import hashlib
import hmac
import io
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tarfile
import tempfile
import time
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import Request, urlopen, build_opener, HTTPRedirectHandler, ProxyHandler

APP = Path('/opt/monitor-rf')
RUN = Path('/run/monitor-rf')
TOKEN = Path('/etc/monitor-rf/github.token')
API = 'https://api.github.com/repos/cleziotc/sentinela-raspberry/releases/'
FILES = {'VERSION','monitor.py','radio.py','usb_radio.py','appliance.py','painel.html','admin.html','presets.json'}
LIMIT = 4 * 1024 * 1024


class Redirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        target = urlsplit(newurl)
        if target.scheme != 'https' or not (target.hostname or '').endswith('.githubusercontent.com'):
            raise ValueError('Destino do download inválido')
        # Não encaminhar credencial do GitHub ao servidor de arquivos.
        return Request(newurl, headers={'User-Agent':'Monitor-RF'})


def github(path, binary=False):
    request = Request(API + path, headers={'User-Agent':'Monitor-RF',
                      'Accept':'application/octet-stream' if binary else 'application/vnd.github+json'})
    if TOKEN.exists():
        request.add_unredirected_header('Authorization', 'Bearer '+TOKEN.read_text().strip())
    with build_opener(Redirect()).open(request, timeout=25) as response:
        data = response.read(LIMIT+1)
        if len(data) > LIMIT:
            raise ValueError('Tamanho excedido')
        return data if binary else json.loads(data)


def stable(tag):
    if not re.fullmatch(r'v(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)', tag):
        raise ValueError('Tag inválida')
    return tuple(map(int,tag[1:].split('.')))


def newer(tag, current):
    return stable(tag)+(1,) > stable('v'+current.split('-')[0])+(int('-' not in current),)


def release():
    meta = github('latest')
    tag = meta['tag_name']
    stable(tag)
    if meta.get('draft') or meta.get('prerelease') or not (meta.get('body') or '').strip():
        raise ValueError('Release incompleta')
    name = 'sentinela-raspberry-'+tag+'.tar.gz'
    assets = {a['name']:str(int(a['id'])) for a in meta['assets'] if a['state']=='uploaded'}
    details = dict(notes=meta['body'][:4000], published=meta.get('published_at'),
                   checked=int(time.time()))
    return tag, assets[name], assets[name+'.sha256'], details


def stage(tag, raw, checksum):
    stable(tag)
    digest = checksum.decode('ascii').split()[0].lower()
    if not hmac.compare_digest(hashlib.sha256(raw).hexdigest(),digest):
        raise ValueError('SHA-256 divergente')
    base = APP/'releases'
    with tempfile.TemporaryDirectory(dir=base) as tmp:
        new = Path(tmp)/'app'
        new.mkdir(mode=0o755)
        seen = set()
        with tarfile.open(fileobj=io.BytesIO(raw), mode='r:gz') as archive:
            for item in archive:
                if (item.name not in FILES or not item.isfile() or item.name in seen
                        or not 0 < item.size <= 1024*1024):
                    raise ValueError('Item não permitido')
                content = archive.extractfile(item).read()
                if item.name.endswith('.py'):
                    compile(content, item.name, 'exec')
                dest = new/item.name
                dest.write_bytes(content)
                dest.chmod(0o644)
                seen.add(item.name)
        if seen != FILES or (new/'VERSION').read_text().strip() != tag[1:]:
            raise ValueError('Conteúdo incompleto ou versão divergente')
        final = base/(tag+'-'+digest[:16])
        if not final.exists():
            new.rename(final)
        return final


def link(name, target):
    tmp = APP/(name+'.next')
    tmp.unlink(missing_ok=True)
    tmp.symlink_to(target)
    tmp.replace(APP/name)


def probe():
    with build_opener(ProxyHandler({})).open('http://127.0.0.1:8091/state',timeout=2) as r:
        value = json.load(r)
    ok = {i for i,c in enumerate(value['channels']) if c['m'] and not c['error']}
    return value['box']['version'], ok, value['box']['ready']


def restart(target, baseline):
    subprocess.run(['systemctl','restart','monitor-rf.service'],check=True,timeout=45)
    end = time.monotonic()+35
    while time.monotonic()<end:
        time.sleep(1)
        try:
            version, active, ready = probe()
            if (version == (target/'VERSION').read_text().strip() and baseline[1] <= active
                    and (not baseline[2] or ready)):
                return
        except (OSError, ValueError, KeyError):
            pass
    raise RuntimeError('Serviço não ficou pronto')


def swap(target):
    old = (APP/'current').resolve(strict=True)
    if target.parent != APP/'releases' or target == old or not target.is_dir():
        raise ValueError('Destino inválido')
    baseline = probe()
    link('current',target)
    try:
        restart(target,baseline)
    except Exception:
        link('current',old)
        restart(old,baseline)
        return 'Falha no teste de saúde. A versão anterior foi restaurada.'
    link('previous',old)
    return 'Versão ativada e serviço verificado.'


def status(message, busy=False, latest=None, details=None):
    current = (APP/'current/VERSION').read_text().strip()
    data = dict(message=message, busy=busy, latest=latest, available=bool(latest and newer(latest,current)),
                previous=(APP/'previous').is_dir())
    try:
        old = json.loads((APP/'update.json').read_text())
    except (OSError,ValueError):
        old = {}
    if details:
        data.update(details)
    elif old.get('checked'):
        data['checked'] = old['checked']
    history = old.get('history',[])
    if not busy:
        history = [dict(ts=int(time.time()),version=current,message=message)] + history[:19]
    data['history'] = history
    data['access'] = TOKEN.is_file()
    tmp = APP/'update.tmp'
    tmp.write_text(json.dumps(data))
    tmp.chmod(0o644)
    tmp.replace(APP/'update.json')


def run(action, requested=None):
    if action == 'rollback':
        status('Restaurando…',True)
        status(swap((APP/'previous').resolve(strict=True)))
        return
    status('Consultando as releases…',True)
    tag, artifact, checksum, details = release()
    current = (APP/'current/VERSION').read_text().strip()
    if not newer(tag,current):
        status('Nenhuma versão estável mais recente.',latest=tag,details=details)
    elif action == 'check':
        status('Versão disponível. A instalação é manual.',latest=tag,details=details)
    elif action == 'install':
        # Instalar apenas a versão que o administrador viu na consulta.
        if tag != requested:
            status('A release mudou. Confira a versão antes de instalar.',latest=tag,details=details)
            return
        status('Validando pacote e reiniciando o monitor…',True)
        path = stage(tag, github('assets/'+artifact,True), github('assets/'+checksum,True))
        status(swap(path),latest=tag,details=details)


if __name__ == '__main__':
    with (APP/'update.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        for action in ('check','install','rollback'):
            marker = RUN/action
            if not marker.exists():
                continue
            marker.unlink()
            try:
                requested = None
                if action=='install':
                    previous = json.loads((APP/'update.json').read_text())
                    if previous.get('available'):
                        requested = previous.get('latest')
                run(action, requested)
            except HTTPError as e:
                status(f'GitHub HTTP {e.code}. Confira a permissão de leitura e se existe release estável.', details=dict(checked=int(time.time())))
            except Exception as e:
                status('Operação não concluída. Confira a versão em uso e os logs. '+type(e).__name__)
                raise
